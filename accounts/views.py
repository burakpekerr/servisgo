from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.db.models import Avg, Count, Case, When, Value, IntegerField
from django.utils import timezone
from django.core.paginator import Paginator
from datetime import datetime, timedelta, date
from decimal import Decimal
from types import SimpleNamespace
from django.db import transaction, IntegrityError

from .models import (
    User,
    SubscriptionHistory,
    CustomerCoupon,
    MonthlyCustomerSpending,
)
from services.models import Service
from appointments.models import (
    Appointment,
    Review,
    Payment,
    ServiceOffer,
    AvailableSlot,
    Notification,
    CustomerVehicle,
)

COMMISSION_RATE = 0.05

CUSTOMER_MONTHLY_COUPON_MAX_ORDER_AMOUNT = Decimal('14999.00')
CUSTOMER_MONTHLY_COUPON_PERCENT = 50
CUSTOMER_PLUS_PRICE = Decimal('2999.00')
CUSTOMER_PLUS_DURATION_DAYS = 30

CUSTOMER_SPENDING_TARGETS = [
    (Decimal('10000.00'), Decimal('1000.00')),
    (Decimal('20000.00'), Decimal('2000.00')),
    (Decimal('30000.00'), Decimal('3000.00')),
]

CUSTOMER_COUPONS_PREVIEW_LIMIT = 3
CUSTOMER_APPOINTMENTS_PREVIEW_LIMIT = 3
CUSTOMER_SERVICES_PREVIEW_LIMIT = 3
CUSTOMER_VEHICLES_PREVIEW_LIMIT = 3

PERIODIC_MAINTENANCE_KEYWORDS = ['periyodik bakım', 'bakım']


def calculate_commission_details(amount):
    try:
        amount = float(amount or 0)
    except (TypeError, ValueError):
        amount = 0

    commission_amount = amount * COMMISSION_RATE
    net_amount = amount - commission_amount

    return {
        'gross_amount': amount,
        'commission_rate': int(COMMISSION_RATE * 100),
        'commission_amount': commission_amount,
        'net_amount': net_amount,
    }


def get_pending_payment_session_key(user_id, service_id):
    return f'pending_payment_{user_id}_{service_id}'


def get_pending_subscription_session_key(user_id):
    return f'pending_subscription_{user_id}'


def get_pending_customer_subscription_session_key(user_id):
    return f'pending_customer_subscription_{user_id}'


def build_payment_preview(service, selected_offer, selected_slot, note, vehicle=None):
    return SimpleNamespace(
        service=service,
        service_type=selected_offer.title,
        appointment_date=selected_slot.slot_date,
        appointment_time=selected_slot.slot_time,
        note=note,
        estimated_price=selected_offer.price,
        vehicle=vehicle,
    )


def get_subscription_plan_details():
    return {
        'free': {
            'key': 'free',
            'name': 'Temel',
            'title': 'Temel / Ücretsiz',
            'price': 0,
            'duration_days': 0,
            'badge': '',
            'description': 'Yeni başlayan servisler için temel kullanım paketi.',
            'features': [
                'Standart profil görünümü',
                'Temel servis paneli kullanımı',
                'Normal listeleme sırası',
                'Standart müşteri erişimi',
            ]
        },
        'plus': {
            'key': 'plus',
            'name': 'Plus',
            'title': 'Plus',
            'price': 9999,
            'duration_days': 30,
            'badge': 'En Popüler',
            'description': 'Daha fazla görünürlük, daha güçlü vitrin ve daha fazla müşteri dönüşü isteyen servisler için geliştirilmiş plan.',
            'features': [
                'Standart servislere göre daha yüksek listeleme önceliği',
                'Servis kartlarında Plus rozeti ile öne çıkma',
                'Arama ve listeleme ekranlarında daha güçlü görünürlük',
                'Müşteri karar anında daha profesyonel vitrin sunumu',
                'Öncelikli destek erişimi',
            ]
        },
        'pro': {
            'key': 'pro',
            'name': 'Pro',
            'title': 'Pro',
            'price': 14999,
            'duration_days': 30,
            'badge': 'En Premium',
            'description': 'Markasını premium seviyede konumlandırmak, en üst görünürlüğü almak ve maksimum güven algısı oluşturmak isteyen servisler için.',
            'features': [
                'Sistemde en yüksek listeleme önceliği',
                'Plus’a göre daha güçlü premium görünürlük avantajı',
                'Pro servis rozeti ile maksimum güven ve prestij etkisi',
                'Detay ve listeleme sayfalarında en üst seviye vitrin konumlandırması',
                'Yoğun rekabette öne çıkmak için premium servis algısı',
                'En öncelikli destek ve gelecekte eklenecek özel Pro ayrıcalıkları',
            ]
        }
    }


def get_customer_subscription_plan_details():
    return {
        'free': {
            'key': 'free',
            'name': 'Temel',
            'title': 'Temel / Ücretsiz',
            'price': Decimal('0.00'),
            'duration_days': 0,
            'badge': '',
            'description': 'Standart müşteri kullanımı için ücretsiz plan.',
            'features': [
                'Standart servis arama',
                'Normal randevu oluşturma',
                'Temel müşteri paneli kullanımı',
            ]
        },
        'plus': {
            'key': 'plus',
            'name': 'Plus',
            'title': 'Plus',
            'price': CUSTOMER_PLUS_PRICE,
            'duration_days': CUSTOMER_PLUS_DURATION_DAYS,
            'badge': 'Avantajlı Plan',
            'description': 'Kuponlar, ilk hoş geldin hediyesi ve harcadıkça kazan avantajlarıyla müşteri deneyimini güçlendiren plan.',
            'features': [
                'İlk alımda ücretsiz periyodik bakım hediyesi',
                'Abonelik başında aylık %50 kupon',
                'Harcadıkça kazan aylık ödül sistemi',
                'Kuponlarım alanından aktif kuponları görüntüleme',
            ]
        }
    }


def get_subscription_display_name(plan_key):
    plans = get_subscription_plan_details()
    plan = plans.get(plan_key)
    if plan:
        return plan['title']
    return 'Temel / Ücretsiz'


def create_subscription_history_record(
    user,
    previous_plan,
    new_plan,
    action_type,
    paid_amount=0,
    subscription_start=None,
    subscription_end=None,
    note=''
):
    SubscriptionHistory.objects.create(
        user=user,
        previous_plan=previous_plan,
        new_plan=new_plan,
        action_type=action_type,
        paid_amount=paid_amount,
        subscription_start=subscription_start,
        subscription_end=subscription_end,
        note=note
    )


def refresh_user_subscription(user):
    if user.subscription_end and user.subscription_end < timezone.now():
        previous_plan = user.subscription_plan

        if previous_plan != 'free':
            create_subscription_history_record(
                user=user,
                previous_plan=previous_plan,
                new_plan='free',
                action_type='expired',
                paid_amount=0,
                subscription_start=user.subscription_start,
                subscription_end=user.subscription_end,
                note='Ücretli abonelik süresi dolduğu için hesap otomatik olarak ücretsiz plana geçirildi.'
            )

        user.subscription_plan = 'free'
        user.subscription_start = None
        user.subscription_end = None
        user.is_subscription_active = False
        user.save()

    return user


def get_upgrade_payment_amount(user, target_plan):
    plans = get_subscription_plan_details()
    target_plan_data = plans.get(target_plan)

    if not target_plan_data or target_plan == 'free':
        return 0

    target_price = target_plan_data['price']
    current_plan = user.subscription_plan
    is_active_paid_plan = (
        user.is_subscription_active and
        user.subscription_end and
        user.subscription_end > timezone.now() and
        current_plan in ['plus', 'pro']
    )

    if is_active_paid_plan:
        current_price = plans.get(current_plan, {}).get('price', 0)

        if current_plan == 'plus' and target_plan == 'pro':
            return max(target_price - current_price, 0)
        if current_plan == 'pro' and target_plan == 'plus':
            return 0
        if current_plan == target_plan:
            return 0

    return target_price


def get_customer_upgrade_payment_amount(user, target_plan):
    customer_plans = get_customer_subscription_plan_details()
    target_plan_data = customer_plans.get(target_plan)

    if not target_plan_data or target_plan == 'free':
        return Decimal('0.00')

    if user.subscription_plan == target_plan and user.is_customer_plus_active():
        return Decimal('0.00')

    return Decimal(str(target_plan_data['price']))


def build_subscription_preview(user, target_plan):
    plans = get_subscription_plan_details()
    current_plan_data = plans.get(user.subscription_plan, plans['free'])
    target_plan_data = plans.get(target_plan, plans['free'])
    payable_amount = get_upgrade_payment_amount(user, target_plan)

    is_upgrade = user.subscription_plan != 'free' and target_plan in ['plus', 'pro']
    keep_existing_end_date = (
        user.is_subscription_active and
        user.subscription_end and
        user.subscription_end > timezone.now() and
        user.subscription_plan == 'plus' and
        target_plan == 'pro'
    )

    if keep_existing_end_date:
        start_date = user.subscription_start
        end_date = user.subscription_end
    else:
        start_date = timezone.now()
        end_date = timezone.now() + timedelta(days=target_plan_data.get('duration_days', 30))

    return SimpleNamespace(
        current_plan=user.subscription_plan,
        current_plan_title=current_plan_data['title'],
        target_plan=target_plan,
        target_plan_title=target_plan_data['title'],
        price=target_plan_data['price'],
        payable_amount=payable_amount,
        duration_days=target_plan_data.get('duration_days', 30),
        start_date=start_date,
        end_date=end_date,
        is_upgrade=is_upgrade,
        keep_existing_end_date=keep_existing_end_date,
    )


def build_customer_subscription_preview(user, target_plan):
    plans = get_customer_subscription_plan_details()
    current_plan_data = plans.get(user.subscription_plan, plans['free'])
    target_plan_data = plans.get(target_plan, plans['free'])
    payable_amount = get_customer_upgrade_payment_amount(user, target_plan)

    start_date = timezone.now()
    end_date = timezone.now() + timedelta(days=target_plan_data.get('duration_days', 30))

    return SimpleNamespace(
        current_plan=user.subscription_plan,
        current_plan_title=current_plan_data['title'],
        target_plan=target_plan,
        target_plan_title=target_plan_data['title'],
        price=target_plan_data.get('price', Decimal('0.00')),
        payable_amount=payable_amount,
        duration_days=target_plan_data.get('duration_days', 30),
        start_date=start_date,
        end_date=end_date,
        is_upgrade=user.subscription_plan != 'free' and target_plan == 'plus',
        keep_existing_end_date=False,
    )


def is_periodic_maintenance_offer(offer_title):
    normalized = (offer_title or '').strip().lower()
    return any(keyword in normalized for keyword in PERIODIC_MAINTENANCE_KEYWORDS)


def create_customer_coupon(
    user,
    title,
    description,
    coupon_type,
    discount_type,
    percentage_value=0,
    fixed_amount=0,
    max_order_amount=None,
    expires_at=None,
    only_for_service_title=None
):
    return CustomerCoupon.objects.create(
        user=user,
        title=title,
        description=description,
        coupon_type=coupon_type,
        discount_type=discount_type,
        percentage_value=percentage_value,
        fixed_amount=fixed_amount,
        max_order_amount=max_order_amount,
        expires_at=expires_at,
        only_for_service_title=only_for_service_title
    )


def create_welcome_free_maintenance_coupon_if_needed(user):
    if user.role != 'customer' or not user.is_customer_plus_active():
        return None

    existing_coupon = CustomerCoupon.objects.filter(
        user=user,
        coupon_type='welcome_free_maintenance'
    ).exists()

    if existing_coupon or (user.customer_has_ever_had_plus and user.customer_welcome_free_maintenance_used):
        return None

    if user.customer_has_ever_had_plus:
        return create_customer_coupon(
            user=user,
            title='Plus Hoş Geldin Hediyesi',
            description='İlk Plus aboneliğine özel ücretsiz periyodik bakım kuponu.',
            coupon_type='welcome_free_maintenance',
            discount_type='free_service',
            only_for_service_title='Periyodik Bakım'
        )

    return None


def create_monthly_customer_percent_coupon_if_needed(user):
    if user.role != 'customer' or not user.is_customer_plus_active():
        return None

    today = timezone.localdate()

    if (
        user.customer_last_monthly_coupon_date and
        user.customer_last_monthly_coupon_date.year == today.year and
        user.customer_last_monthly_coupon_date.month == today.month
    ):
        return None

    existing_monthly_coupon = CustomerCoupon.objects.filter(
        user=user,
        coupon_type='monthly_percent_50',
        created_at__year=today.year,
        created_at__month=today.month
    ).exists()

    if existing_monthly_coupon:
        user.customer_last_monthly_coupon_date = today
        user.save(update_fields=['customer_last_monthly_coupon_date'])
        return None

    next_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
    expires_at = timezone.make_aware(datetime.combine(next_month, datetime.min.time()))

    coupon = create_customer_coupon(
        user=user,
        title='Aylık %50 İndirim Kuponu',
        description='Plus aboneliğe özel aylık %50 indirim kuponu.',
        coupon_type='monthly_percent_50',
        discount_type='percentage',
        percentage_value=CUSTOMER_MONTHLY_COUPON_PERCENT,
        max_order_amount=CUSTOMER_MONTHLY_COUPON_MAX_ORDER_AMOUNT,
        expires_at=expires_at
    )

    user.customer_last_monthly_coupon_date = today
    user.save(update_fields=['customer_last_monthly_coupon_date'])
    return coupon


def get_or_create_monthly_spending_progress(user):
    today = timezone.localdate()
    progress, _ = MonthlyCustomerSpending.objects.get_or_create(
        user=user,
        year=today.year,
        month=today.month,
        defaults={'total_spent': Decimal('0.00')}
    )
    return progress


def sync_customer_monthly_spending_progress(user):
    progress = get_or_create_monthly_spending_progress(user)
    month_total = Decimal('0.00')

    completed_appointments = Appointment.objects.filter(
        customer=user,
        status='completed',
        appointment_date__year=progress.year,
        appointment_date__month=progress.month
    )

    for appointment in completed_appointments:
        payment = Payment.objects.filter(
            appointment=appointment,
            payment_status='paid'
        ).first()
        if payment:
            try:
                month_total += Decimal(str(payment.amount or 0))
            except Exception:
                pass

    progress.total_spent = month_total
    progress.save(update_fields=['total_spent', 'updated_at'])
    return progress


def create_spending_reward_coupon_if_needed(user, progress):
    created_coupons = []

    if not user.is_customer_plus_active():
        return created_coupons

    today = timezone.localdate()
    next_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
    expires_at = timezone.make_aware(datetime.combine(next_month, datetime.min.time()))

    reward_map = [
        (Decimal('10000.00'), Decimal('1000.00'), 'reward_500_claimed', 'Aylık 10.000 TL harcama hedefi ödülü.'),
        (Decimal('20000.00'), Decimal('2000.00'), 'reward_750_claimed', 'Aylık 20.000 TL harcama hedefi ödülü.'),
        (Decimal('30000.00'), Decimal('3000.00'), 'reward_1250_claimed', 'Aylık 30.000 TL harcama hedefi ödülü.'),
    ]

    changed_fields = []
    for target, reward, field_name, description in reward_map:
        if progress.total_spent >= target and not getattr(progress, field_name):
            create_customer_coupon(
                user=user,
                title='Harcadıkça Kazan Ödülü',
                description=description,
                coupon_type='spending_reward',
                discount_type='fixed_amount',
                fixed_amount=reward,
                expires_at=expires_at
            )
            setattr(progress, field_name, True)
            changed_fields.append(field_name)
            created_coupons.append(str(int(target)))

    if changed_fields:
        progress.save(update_fields=changed_fields + ['updated_at'])

    return created_coupons


def get_coupon_discount_amount(coupon, gross_amount):
    gross_amount = Decimal(str(gross_amount or 0))

    if coupon.discount_type == 'free_service':
        return gross_amount

    if coupon.discount_type == 'percentage':
        percentage_value = Decimal(str(coupon.percentage_value or 0))
        return (gross_amount * percentage_value) / Decimal('100')

    if coupon.discount_type == 'fixed_amount':
        fixed_amount = Decimal(str(coupon.fixed_amount or 0))
        return fixed_amount if fixed_amount <= gross_amount else gross_amount

    return Decimal('0.00')


def validate_customer_coupon_for_payment(user, coupon_code, offer_title, gross_amount):
    coupon_code = (coupon_code or '').strip().upper()
    gross_amount = Decimal(str(gross_amount or 0))

    if not coupon_code:
        return {'success': False, 'message': 'Kupon kodu boş.'}

    if not user.is_customer_plus_active():
        return {
            'success': False,
            'message': 'Kupon kullanabilmek için aktif Plus aboneliğin bulunmalıdır.'
        }

    if coupon_code == 'PLUS':
        coupon = CustomerCoupon.objects.filter(
            user=user,
            coupon_type='welcome_free_maintenance',
            is_active=True,
            is_used=False
        ).order_by('-created_at').first()
    else:
        coupon = CustomerCoupon.objects.filter(
            user=user,
            code__iexact=coupon_code,
            is_active=True,
            is_used=False
        ).order_by('-created_at').first()

    if not coupon:
        return {'success': False, 'message': 'Girilen kupon geçersiz veya kullanım için uygun değil.'}

    if not coupon.is_valid():
        return {'success': False, 'message': 'Bu kupon artık kullanılamaz.'}

    if coupon.coupon_type == 'welcome_free_maintenance' and not is_periodic_maintenance_offer(offer_title):
        return {
            'success': False,
            'message': 'Bu kupon yalnızca periyodik bakım hizmetinde kullanılabilir.'
        }

    if coupon.coupon_type == 'monthly_percent_50' and gross_amount > CUSTOMER_MONTHLY_COUPON_MAX_ORDER_AMOUNT:
        return {
            'success': False,
            'message': 'Aylık %50 indirim kuponu yalnızca 14.999 TL ve altındaki işlemlerde kullanılabilir.'
        }

    discount_amount = get_coupon_discount_amount(coupon, gross_amount)
    final_amount = gross_amount - discount_amount
    if final_amount < Decimal('0.00'):
        final_amount = Decimal('0.00')

    return {
        'success': True,
        'coupon': coupon,
        'discount_amount': discount_amount,
        'final_amount': final_amount,
    }


def get_services_queryset():
    return Service.objects.select_related('user').annotate(
        average_rating_value=Avg('review__rating'),
        review_count=Count('review'),
        subscription_priority=Case(
            When(user__subscription_plan='pro', user__is_subscription_active=True, then=Value(3)),
            When(user__subscription_plan='plus', user__is_subscription_active=True, then=Value(2)),
            default=Value(1),
            output_field=IntegerField()
        )
    ).order_by('-subscription_priority', '-average_rating_value', '-review_count', '-id')


def get_customer_notifications_context(user_id):
    notifications = Notification.objects.filter(user_id=user_id).order_by('-created_at')
    unread_count = notifications.filter(is_read=False).count()
    return notifications, unread_count


def attach_payment_data_to_appointments(appointments):
    for appointment in appointments:
        payment = Payment.objects.filter(appointment=appointment).first()

        if payment:
            appointment.paid_amount = payment.amount
            appointment.payment_status = payment.payment_status
            appointment.display_gross_amount = getattr(appointment, 'original_price', None) or getattr(appointment, 'gross_amount', None) or payment.amount
            appointment.display_discount_amount = getattr(appointment, 'discount_amount', None) or getattr(payment, 'coupon_discount_amount', Decimal('0.00')) or Decimal('0.00')
            appointment.display_paid_amount = getattr(appointment, 'final_price', None) or getattr(payment, 'customer_paid_amount', None) or payment.amount

            commission_details = calculate_commission_details(payment.amount)
            appointment.gross_amount = commission_details['gross_amount']
            appointment.commission_rate = commission_details['commission_rate']
            appointment.commission_amount = commission_details['commission_amount']
            appointment.net_amount = commission_details['net_amount']
        else:
            appointment.paid_amount = 0
            appointment.payment_status = 'unpaid'
            appointment.gross_amount = 0
            appointment.commission_rate = int(COMMISSION_RATE * 100)
            appointment.commission_amount = 0
            appointment.net_amount = 0
            appointment.display_gross_amount = getattr(appointment, 'estimated_price', None) or Decimal('0.00')
            appointment.display_discount_amount = Decimal('0.00')
            appointment.display_paid_amount = getattr(appointment, 'estimated_price', None) or Decimal('0.00')

        appointment.has_review = Review.objects.filter(appointment=appointment).exists()

    return appointments


def group_appointments_by_status(appointments):
    return {
        'pending': [a for a in appointments if a.status == 'pending'],
        'approved': [a for a in appointments if a.status == 'approved'],
        'completed': [a for a in appointments if a.status == 'completed'],
        'rejected': [a for a in appointments if a.status == 'rejected'],
    }


def build_previous_services_from_appointments(appointments):
    previous_service_ids = []
    for appointment in appointments:
        if appointment.service and appointment.service.id not in previous_service_ids:
            previous_service_ids.append(appointment.service.id)

    if not previous_service_ids:
        return []

    services_map = {
        service.id: service
        for service in get_services_queryset().filter(id__in=previous_service_ids)
    }

    return [
        services_map[service_id]
        for service_id in previous_service_ids
        if service_id in services_map
    ]


def get_service_dashboard_data(service):
    visible_appointments = list(
        Appointment.objects.filter(
            service=service,
            is_visible_to_service=True
        ).select_related('customer', 'vehicle').order_by('-created_at')
    )

    all_appointments = list(
        Appointment.objects.filter(service=service).select_related('customer', 'vehicle').order_by('-created_at')
    )

    reviews = Review.objects.filter(service=service).order_by('-created_at')
    offers = list(ServiceOffer.objects.filter(service=service).order_by('title'))

    average_rating = reviews.aggregate(Avg('rating'))['rating__avg']
    review_count = reviews.count()

    visible_appointments = attach_payment_data_to_appointments(visible_appointments)
    all_appointments = attach_payment_data_to_appointments(all_appointments)

    total_gross_earnings = 0
    total_commission_amount = 0
    total_net_earnings = 0

    for appointment in all_appointments:
        payment = Payment.objects.filter(appointment=appointment).first()

        if appointment.status == 'completed' and payment and payment.payment_status == 'paid':
            total_gross_earnings += appointment.gross_amount
            total_commission_amount += appointment.commission_amount
            total_net_earnings += appointment.net_amount

    grouped = group_appointments_by_status(visible_appointments)

    return {
        'appointments': visible_appointments,
        'reviews': reviews,
        'offers': offers,
        'average_rating': average_rating or 0,
        'review_count': review_count,
        'total_gross_earnings': total_gross_earnings,
        'total_commission_amount': total_commission_amount,
        'total_net_earnings': total_net_earnings,
        'pending_appointments': grouped['pending'],
        'approved_appointments': grouped['approved'],
        'completed_appointments': grouped['completed'],
        'rejected_appointments': grouped['rejected'],
        'pending_count': len(grouped['pending']),
        'approved_count': len(grouped['approved']),
        'completed_count': len(grouped['completed']),
        'rejected_count': len(grouped['rejected']),
    }


def handle_service_offer_forms(request, service, redirect_url):
    form_type = request.POST.get('form_type')

    if form_type == 'offer':
        title = request.POST.get('title')
        price = request.POST.get('price')

        if title and price:
            ServiceOffer.objects.create(service=service, title=title, price=price)
        return redirect(redirect_url)

    if form_type == 'update_offer':
        offer_id = request.POST.get('offer_id')
        title = request.POST.get('title')
        price = request.POST.get('price')

        try:
            offer = ServiceOffer.objects.get(id=offer_id, service=service)
            if title and price:
                offer.title = title
                offer.price = price
                offer.save()
        except ServiceOffer.DoesNotExist:
            pass

        return redirect(redirect_url)

    if form_type == 'delete_offer':
        offer_id = request.POST.get('offer_id')
        try:
            offer = ServiceOffer.objects.get(id=offer_id, service=service)
            offer.delete()
        except ServiceOffer.DoesNotExist:
            pass
        return redirect(redirect_url)

    return None


def home(request):
    return render(request, 'home.html')


def register_choice(request):
    return render(request, 'register_choice.html')


def customer_register(request):
    if request.method == 'POST':
        full_name = (request.POST.get('full_name') or '').strip()
        email = (request.POST.get('email') or '').strip()
        password = request.POST.get('password')
        phone = (request.POST.get('phone') or '').strip()
        address = (request.POST.get('address') or '').strip()

        if not all([full_name, email, password, phone, address]):
            return render(request, 'customer_register.html', {'error': 'Lütfen tüm alanları doldurun.'})

        if User.objects.filter(email__iexact=email).exists():
            return render(request, 'customer_register.html', {'error': 'Bu e-posta adresi zaten kayıtlı.'})

        User.objects.create(
            full_name=full_name,
            email=email,
            password=password,
            phone=phone,
            address=address,
            role='customer'
        )
        return redirect('/')

    return render(request, 'customer_register.html')


def service_register(request):
    if request.method == 'POST':
        full_name = (request.POST.get('full_name') or '').strip()
        email = (request.POST.get('email') or '').strip()
        password = request.POST.get('password')
        phone = (request.POST.get('phone') or '').strip()

        service_name = (request.POST.get('service_name') or '').strip()
        owner_name = (request.POST.get('owner_name') or '').strip()
        city = (request.POST.get('city') or '').strip()
        district = (request.POST.get('district') or '').strip()
        address = (request.POST.get('address') or '').strip()
        description = (request.POST.get('description') or '').strip()
        working_hours = (request.POST.get('working_hours') or '').strip()
        iban = (request.POST.get('iban') or '').upper().replace(' ', '')
        service_image = request.FILES.get('service_image')

        if not all([
            full_name, email, password, phone,
            service_name, owner_name, city, district,
            address, description, working_hours, iban
        ]):
            return render(request, 'service_register.html', {
                'error': 'Lütfen tüm zorunlu alanları doldurun.'
            })

        if User.objects.filter(email__iexact=email).exists():
            return render(request, 'service_register.html', {
                'error': 'Bu e-posta adresi zaten kayıtlı.'
            })

        try:
            with transaction.atomic():
                user = User.objects.create(
                    full_name=full_name,
                    email=email,
                    password=password,
                    phone=phone,
                    role='service'
                )

                Service.objects.create(
                    user=user,
                    service_name=service_name,
                    owner_name=owner_name,
                    phone=phone,
                    city=city,
                    district=district,
                    address=address,
                    description=description,
                    working_hours=working_hours,
                    iban=iban,
                    service_image=service_image
                )

            return redirect('/')

        except IntegrityError:
            return render(request, 'service_register.html', {
                'error': 'Bu e-posta adresi zaten kayıtlı veya kayıt sırasında bir çakışma oluştu.'
            })
        except Exception:
            return render(request, 'service_register.html', {
                'error': 'Servis kaydı oluşturulurken bir hata oluştu. Lütfen bilgileri kontrol edip tekrar deneyin.'
            })

    return render(request, 'service_register.html')


def login_view(request):
    error = None
    success = request.GET.get('success')

    if request.method == 'POST':
        email = (request.POST.get('email') or '').strip()
        password = request.POST.get('password')
        login_type = request.POST.get('login_type')

        try:
            user = User.objects.get(email=email, password=password)
            refresh_user_subscription(user)

            if login_type == 'customer' and user.role != 'customer':
                error = 'Bu giriş ekranı sadece müşteri hesapları içindir.'
            elif login_type == 'service' and user.role != 'service':
                error = 'Bu giriş ekranı sadece servis hesapları içindir.'
            else:
                request.session['user_id'] = user.id
                request.session['user_role'] = user.role
                request.session['user_name'] = user.full_name

                if user.role == 'customer':
                    return redirect('/customer/panel/')
                if user.role == 'service':
                    return redirect('/service/panel/')
                return redirect('/admin/')
        except User.DoesNotExist:
            error = 'E-posta veya şifre hatalı.'

    return render(request, 'login.html', {'error': error, 'success': success})


def forgot_password_view(request):
    error = None
    reset_type = request.GET.get('type') or request.POST.get('reset_type') or 'customer'

    if reset_type not in ['customer', 'service']:
        reset_type = 'customer'

    if request.method == 'POST':
        email = (request.POST.get('email') or '').strip()

        if not email:
            error = 'Lütfen e-posta adresinizi girin.'
            return render(request, 'forgot_password.html', {'error': error, 'reset_type': reset_type})

        try:
            user = User.objects.get(email=email, role=reset_type)
            request.session['reset_user_id'] = user.id
            request.session['reset_user_role'] = user.role
            return redirect(f'/reset-password/?type={reset_type}')
        except User.DoesNotExist:
            if reset_type == 'service':
                error = 'Bu e-posta adresi servis hesabı olarak sisteme kayıtlı değil.'
            else:
                error = 'Bu e-posta adresi müşteri hesabı olarak sisteme kayıtlı değil.'

    return render(request, 'forgot_password.html', {'error': error, 'reset_type': reset_type})


def reset_password_view(request):
    error = None
    reset_user_id = request.session.get('reset_user_id')
    if not reset_user_id:
        return redirect('/forgot-password/')

    try:
        user = User.objects.get(id=reset_user_id)
    except User.DoesNotExist:
        request.session.pop('reset_user_id', None)
        return redirect('/forgot-password/')

    if request.method == 'POST':
        new_password = request.POST.get('new_password')
        confirm_password = request.POST.get('confirm_password')

        if not new_password or not confirm_password:
            error = 'Lütfen tüm alanları doldurun.'
            return render(request, 'reset_password.html', {'error': error})

        if new_password != confirm_password:
            error = 'Şifreler eşleşmiyor.'
            return render(request, 'reset_password.html', {'error': error})

        if len(new_password) < 6:
            error = 'Şifre en az 6 karakter olmalıdır.'
            return render(request, 'reset_password.html', {'error': error})

        user.password = new_password
        user.save()

        request.session.pop('reset_user_id', None)
        return redirect('/login/?success=sifre-guncellendi')

    return render(request, 'reset_password.html', {'error': error})


def customer_panel(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    user = User.objects.get(id=user_id)
    refresh_user_subscription(user)

    is_plus_active = user.is_customer_plus_active()
    if is_plus_active:
        create_monthly_customer_percent_coupon_if_needed(user)
        create_welcome_free_maintenance_coupon_if_needed(user)

    monthly_spending_progress = sync_customer_monthly_spending_progress(user)
    if is_plus_active:
        create_spending_reward_coupon_if_needed(user, monthly_spending_progress)

    all_customer_coupons = CustomerCoupon.objects.filter(user=user).order_by('-created_at')
    active_customer_coupons = all_customer_coupons.filter(is_active=True, is_used=False)

    customer_vehicles = list(
        CustomerVehicle.objects.filter(customer=user, is_active=True).order_by('-created_at')
    )

    appointments = list(
        Appointment.objects.filter(
            customer_id=user_id,
            is_visible_to_customer=True
        ).select_related('service', 'vehicle').order_by('-created_at')
    )
    appointments = attach_payment_data_to_appointments(appointments)
    grouped_appointments = group_appointments_by_status(appointments)

    previous_services = build_previous_services_from_appointments(appointments)

    current_customer_subscription = get_customer_subscription_plan_details().get(
        user.subscription_plan,
        get_customer_subscription_plan_details()['free']
    )

    notifications, unread_notification_count = get_customer_notifications_context(user_id)

    if is_plus_active:
        current_month_target = Decimal('30000.00')
        current_month_spent = monthly_spending_progress.total_spent or Decimal('0.00')
        current_month_remaining = monthly_spending_progress.get_remaining_for_next_target()
    else:
        current_month_target = Decimal('30000.00')
        current_month_spent = Decimal('0.00')
        current_month_remaining = Decimal('10000.00')

    return render(request, 'customer_panel.html', {
        'appointments': appointments,
        'appointments_total_count': len(appointments),
        'recent_appointments': appointments[:CUSTOMER_APPOINTMENTS_PREVIEW_LIMIT],
        'appointments_preview_limit': CUSTOMER_APPOINTMENTS_PREVIEW_LIMIT,

        'pending_count': len(grouped_appointments['pending']),
        'approved_count': len(grouped_appointments['approved']),
        'completed_count': len(grouped_appointments['completed']),
        'rejected_count': len(grouped_appointments['rejected']),

        'services': previous_services[:CUSTOMER_SERVICES_PREVIEW_LIMIT],
        'previous_services': previous_services[:CUSTOMER_SERVICES_PREVIEW_LIMIT],
        'services_total_count': len(previous_services),
        'services_preview_limit': CUSTOMER_SERVICES_PREVIEW_LIMIT,

        'customer_vehicles': customer_vehicles[:CUSTOMER_VEHICLES_PREVIEW_LIMIT],
        'vehicles_total_count': len(customer_vehicles),
        'vehicles_preview_limit': CUSTOMER_VEHICLES_PREVIEW_LIMIT,

        'customer_user': user,
        'customer_coupons': active_customer_coupons[:CUSTOMER_COUPONS_PREVIEW_LIMIT],
        'customer_coupons_total_count': all_customer_coupons.count(),
        'active_customer_coupons': active_customer_coupons,
        'coupons_preview_limit': CUSTOMER_COUPONS_PREVIEW_LIMIT,

        'current_customer_subscription': current_customer_subscription,
        'customer_subscription_end': user.subscription_end,
        'customer_is_subscription_active': user.is_subscription_active,
        'customer_remaining_subscription_days': user.get_remaining_subscription_days(),
        'customer_has_ever_had_plus': user.customer_has_ever_had_plus,
        'customer_welcome_free_maintenance_used': user.customer_welcome_free_maintenance_used,

        'customer_spending_rewards_active': is_plus_active,
        'monthly_spending_progress': monthly_spending_progress,
        'monthly_spending_total': current_month_spent,
        'monthly_spending_target': current_month_target,
        'monthly_spending_remaining': current_month_remaining,
        'spending_targets': CUSTOMER_SPENDING_TARGETS,
        'monthly_coupon_max_order_amount': CUSTOMER_MONTHLY_COUPON_MAX_ORDER_AMOUNT,

        'notifications': notifications,
        'unread_notification_count': unread_notification_count,
        'payment_success': request.GET.get('payment') == 'success',
        'payment_success_appointment_id': request.GET.get('appointment_id'),
        'commission_rate': int(COMMISSION_RATE * 100),
    })


def customer_profile_edit_page(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    try:
        user = User.objects.get(id=user_id)
        refresh_user_subscription(user)
    except User.DoesNotExist:
        return redirect('/login/')

    success_key = request.GET.get('success')
    error_key = request.GET.get('error')

    active_vehicle_count = CustomerVehicle.objects.filter(customer=user, is_active=True).count()
    completed_appointments_count = Appointment.objects.filter(
        customer=user,
        status='completed',
        is_visible_to_customer=True
    ).count()
    active_coupon_count = CustomerCoupon.objects.filter(
        user=user,
        is_active=True,
        is_used=False
    ).count()

    if request.method == 'POST':
        form_type = request.POST.get('form_type')

        if form_type == 'profile_info':
            full_name = (request.POST.get('full_name') or '').strip()
            email = (request.POST.get('email') or '').strip()
            phone = (request.POST.get('phone') or '').strip()
            address = (request.POST.get('address') or '').strip()

            if not all([full_name, email, phone, address]):
                return redirect('/customer/profile/edit/?error=missing')

            if User.objects.filter(email__iexact=email).exclude(id=user.id).exists():
                return redirect('/customer/profile/edit/?error=email_exists')

            user.full_name = full_name
            user.email = email
            user.phone = phone
            user.address = address
            user.save(update_fields=['full_name', 'email', 'phone', 'address'])
            request.session['user_name'] = user.full_name
            return redirect('/customer/profile/edit/?success=updated')

        if form_type == 'change_password':
            current_password = request.POST.get('current_password')
            new_password = request.POST.get('new_password')
            confirm_password = request.POST.get('confirm_password')

            if not current_password or not new_password or not confirm_password:
                return redirect('/customer/profile/edit/?error=password_missing')
            if user.password != current_password:
                return redirect('/customer/profile/edit/?error=current_password_wrong')
            if len(new_password) < 6:
                return redirect('/customer/profile/edit/?error=password_short')
            if new_password != confirm_password:
                return redirect('/customer/profile/edit/?error=password_mismatch')

            user.password = new_password
            user.save(update_fields=['password'])
            return redirect('/customer/profile/edit/?success=password_updated')

    return render(request, 'customer_profile_edit.html', {
        'customer_user': user,
        'success_key': success_key,
        'error_key': error_key,
        'active_vehicle_count': active_vehicle_count,
        'completed_appointments_count': completed_appointments_count,
        'active_coupon_count': active_coupon_count,
    })


def customer_coupons_page(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    user = User.objects.get(id=user_id)
    refresh_user_subscription(user)

    if user.is_customer_plus_active():
        create_monthly_customer_percent_coupon_if_needed(user)
        create_welcome_free_maintenance_coupon_if_needed(user)

    coupons_queryset = CustomerCoupon.objects.filter(user=user).order_by('-created_at')
    active_coupons = coupons_queryset.filter(is_active=True, is_used=False)
    passive_coupons = coupons_queryset.exclude(is_active=True, is_used=False)

    notifications, unread_notification_count = get_customer_notifications_context(user_id)
    plans = get_customer_subscription_plan_details()
    current_customer_subscription = plans.get(user.subscription_plan, plans['free'])

    return render(request, 'customer_coupons.html', {
        'customer_user': user,
        'total_coupon_count': coupons_queryset.count(),
        'active_coupon_count': active_coupons.count(),
        'active_coupons': active_coupons,
        'passive_coupons': passive_coupons,
        'current_customer_subscription': current_customer_subscription,
        'customer_subscription': current_customer_subscription,
        'monthly_coupon_max_order_amount': CUSTOMER_MONTHLY_COUPON_MAX_ORDER_AMOUNT,
        'notifications': notifications,
        'unread_notification_count': unread_notification_count,
    })


def delete_customer_coupon(request, coupon_id):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    if request.method != 'POST':
        return redirect('/customer/coupons/')

    try:
        coupon = CustomerCoupon.objects.get(id=coupon_id, user_id=user_id)
    except CustomerCoupon.DoesNotExist:
        return redirect('/customer/coupons/')

    if coupon.is_active and not coupon.is_used:
        return redirect('/customer/coupons/')

    coupon.delete()
    return redirect('/customer/coupons/')


def customer_appointments_page(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    user = User.objects.get(id=user_id)
    refresh_user_subscription(user)

    selected_status = request.GET.get('status', 'all')
    base_queryset = Appointment.objects.filter(
        customer=user,
        is_visible_to_customer=True
    ).select_related('service', 'vehicle').order_by('-created_at')

    status_counts = {
        'pending_count': base_queryset.filter(status='pending').count(),
        'approved_count': base_queryset.filter(status='approved').count(),
        'completed_count': base_queryset.filter(status='completed').count(),
        'rejected_count': base_queryset.filter(status='rejected').count(),
        'total_appointments_count': base_queryset.count(),
    }

    if selected_status in ['pending', 'approved', 'completed', 'rejected']:
        appointments_queryset = base_queryset.filter(status=selected_status)
    else:
        selected_status = 'all'
        appointments_queryset = base_queryset

    appointments = attach_payment_data_to_appointments(list(appointments_queryset))
    previous_services = build_previous_services_from_appointments(appointments)

    paginator = Paginator(appointments, 12)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    notifications, unread_notification_count = get_customer_notifications_context(user_id)

    return render(request, 'customer_appointments.html', {
        'customer_user': user,
        'appointments': page_obj.object_list,
        'appointments_page_obj': page_obj,
        'selected_status': selected_status,
        'services': previous_services,
        'previous_services': previous_services,
        'notifications': notifications,
        'unread_notification_count': unread_notification_count,
        **status_counts,
    })


def customer_services_page(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    user = User.objects.get(id=user_id)
    refresh_user_subscription(user)

    services_queryset = get_services_queryset()
    paginator = Paginator(services_queryset, 12)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    notifications, unread_notification_count = get_customer_notifications_context(user_id)

    return render(request, 'customer_services.html', {
        'customer_user': user,
        'services': page_obj.object_list,
        'services_page_obj': page_obj,
        'notifications': notifications,
        'unread_notification_count': unread_notification_count,
    })


def customer_vehicles_page(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    user = User.objects.get(id=user_id)
    refresh_user_subscription(user)

    vehicles = CustomerVehicle.objects.filter(
        customer=user,
        is_active=True
    ).order_by('-created_at')

    notifications, unread_notification_count = get_customer_notifications_context(user_id)

    success_key = request.GET.get('success')
    error_key = request.GET.get('error')

    success_message = None
    error_message = None

    if success_key == 'added':
        success_message = 'Araç başarıyla eklendi.'
    elif success_key == 'deleted':
        success_message = 'Araç başarıyla silindi.'
    elif success_key == 'updated':
        success_message = 'Araç bilgileri başarıyla güncellendi.'

    if error_key == 'missing':
        error_message = 'Lütfen zorunlu alanları eksiksiz doldurun.'
    elif error_key == 'missing_engine':
        error_message = 'Lütfen motor bilgisini girin.'
    elif error_key == 'invalid_year':
        error_message = 'Geçerli bir araç yılı girin.'
    elif error_key == 'invalid_mileage':
        error_message = 'Geçerli bir kilometre bilgisi girin.'
    elif error_key == 'not_found':
        error_message = 'Araç bulunamadı.'
    elif error_key == 'has_appointments':
        error_message = 'Bu araçla ilişkili randevular bulunduğu için araç silinemez.'
    elif error_key == 'invalid_request':
        error_message = 'Geçersiz işlem.'
    elif error_key == 'duplicate_plate':
        error_message = 'Bu plakaya sahip aktif bir araç zaten kayıtlı.'

    return render(request, 'customer_vehicles.html', {
        'customer_user': user,
        'vehicles': vehicles,
        'notifications': notifications,
        'unread_notification_count': unread_notification_count,
        'success_message': success_message,
        'error_message': error_message,
    })


def add_customer_vehicle(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    if request.method != 'POST':
        return redirect('/customer/vehicles/')

    user = User.objects.get(id=user_id)
    refresh_user_subscription(user)

    brand = (request.POST.get('brand') or '').strip()
    model = (request.POST.get('model') or '').strip()
    year = (request.POST.get('year') or '').strip()
    plate = (request.POST.get('plate') or '').strip().upper()
    fuel_type = (request.POST.get('fuel_type') or 'benzin').strip()
    engine_type = (request.POST.get('engine_type') or '').strip()
    mileage = (request.POST.get('mileage') or '').strip()
    color = (request.POST.get('color') or '').strip()
    note = (request.POST.get('note') or '').strip()

    if not all([brand, model, year, plate, mileage]):
        return redirect('/customer/vehicles/?error=missing')
    if not engine_type:
        return redirect('/customer/vehicles/?error=missing_engine')

    try:
        year_value = int(year)
        if year_value < 1950 or year_value > 2100:
            return redirect('/customer/vehicles/?error=invalid_year')
    except ValueError:
        return redirect('/customer/vehicles/?error=invalid_year')

    try:
        mileage_value = int(mileage)
        if mileage_value < 0:
            return redirect('/customer/vehicles/?error=invalid_mileage')
    except ValueError:
        return redirect('/customer/vehicles/?error=invalid_mileage')

    if CustomerVehicle.objects.filter(customer=user, plate__iexact=plate, is_active=True).exists():
        return redirect('/customer/vehicles/?error=duplicate_plate')

    CustomerVehicle.objects.create(
        customer=user,
        brand=brand,
        model=model,
        year=year_value,
        plate=plate,
        fuel_type=fuel_type,
        engine_type=engine_type,
        mileage=mileage_value,
        color=color if color else None,
        note=note if note else None,
        is_active=True
    )

    return redirect('/customer/vehicles/?success=added')


def delete_customer_vehicle(request, vehicle_id):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    if request.method != 'POST':
        return redirect('/customer/vehicles/?error=invalid_request')

    user = User.objects.get(id=user_id)
    refresh_user_subscription(user)

    try:
        vehicle = CustomerVehicle.objects.get(id=vehicle_id, customer=user, is_active=True)
    except CustomerVehicle.DoesNotExist:
        return redirect('/customer/vehicles/?error=not_found')

    if Appointment.objects.filter(vehicle=vehicle).exists():
        return redirect('/customer/vehicles/?error=has_appointments')

    vehicle.is_active = False
    vehicle.save(update_fields=['is_active'])

    return redirect('/customer/vehicles/?success=deleted')


def customer_vehicle_edit_page(request, vehicle_id):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    user = User.objects.get(id=user_id)
    refresh_user_subscription(user)

    try:
        vehicle = CustomerVehicle.objects.get(id=vehicle_id, customer=user, is_active=True)
    except CustomerVehicle.DoesNotExist:
        return redirect('/customer/vehicles/?error=not_found')

    notifications, unread_notification_count = get_customer_notifications_context(user_id)

    error_key = request.GET.get('error')
    error_message = None

    if error_key == 'missing':
        error_message = 'Lütfen zorunlu alanları eksiksiz doldurun.'
    elif error_key == 'missing_engine':
        error_message = 'Lütfen motor bilgisini girin.'
    elif error_key == 'invalid_year':
        error_message = 'Geçerli bir araç yılı girin.'
    elif error_key == 'invalid_mileage':
        error_message = 'Geçerli bir kilometre bilgisi girin.'
    elif error_key == 'duplicate_plate':
        error_message = 'Bu plakaya sahip başka aktif bir araç zaten kayıtlı.'

    return render(request, 'customer_vehicle_edit.html', {
        'customer_user': user,
        'vehicle': vehicle,
        'notifications': notifications,
        'unread_notification_count': unread_notification_count,
        'error_message': error_message,
    })


def update_customer_vehicle(request, vehicle_id):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    if request.method != 'POST':
        return redirect('/customer/vehicles/')

    user = User.objects.get(id=user_id)
    refresh_user_subscription(user)

    try:
        vehicle = CustomerVehicle.objects.get(id=vehicle_id, customer=user, is_active=True)
    except CustomerVehicle.DoesNotExist:
        return redirect('/customer/vehicles/?error=not_found')

    brand = (request.POST.get('brand') or '').strip()
    model = (request.POST.get('model') or '').strip()
    year = (request.POST.get('year') or '').strip()
    plate = (request.POST.get('plate') or '').strip().upper()
    fuel_type = (request.POST.get('fuel_type') or 'benzin').strip()
    engine_type = (request.POST.get('engine_type') or '').strip()
    mileage = (request.POST.get('mileage') or '').strip()
    color = (request.POST.get('color') or '').strip()
    note = (request.POST.get('note') or '').strip()

    if not all([brand, model, year, plate, mileage]):
        return redirect(f'/customer/vehicles/edit/{vehicle.id}/?error=missing')
    if not engine_type:
        return redirect(f'/customer/vehicles/edit/{vehicle.id}/?error=missing_engine')

    try:
        year_value = int(year)
        if year_value < 1950 or year_value > 2100:
            return redirect(f'/customer/vehicles/edit/{vehicle.id}/?error=invalid_year')
    except ValueError:
        return redirect(f'/customer/vehicles/edit/{vehicle.id}/?error=invalid_year')

    try:
        mileage_value = int(mileage)
        if mileage_value < 0:
            return redirect(f'/customer/vehicles/edit/{vehicle.id}/?error=invalid_mileage')
    except ValueError:
        return redirect(f'/customer/vehicles/edit/{vehicle.id}/?error=invalid_mileage')

    duplicate_vehicle = CustomerVehicle.objects.filter(
        customer=user,
        plate__iexact=plate,
        is_active=True
    ).exclude(id=vehicle.id).exists()

    if duplicate_vehicle:
        return redirect(f'/customer/vehicles/edit/{vehicle.id}/?error=duplicate_plate')

    vehicle.brand = brand
    vehicle.model = model
    vehicle.year = year_value
    vehicle.plate = plate
    vehicle.fuel_type = fuel_type
    vehicle.engine_type = engine_type
    vehicle.mileage = mileage_value
    vehicle.color = color if color else None
    vehicle.note = note if note else None
    vehicle.save()

    return redirect('/customer/vehicles/?success=updated')


def service_panel(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'service':
        return redirect('/')

    try:
        user = User.objects.get(id=user_id)
        refresh_user_subscription(user)
        service = Service.objects.get(user_id=user_id)

        if request.method == 'POST':
            handled_response = handle_service_offer_forms(request, service, '/service/panel/')
            if handled_response:
                return handled_response

        dashboard = get_service_dashboard_data(service)
        offers_preview = dashboard['offers'][:1]
        pending_appointments_preview = dashboard['pending_appointments'][:4]
        reviews_preview = dashboard['reviews'][:3]

        subscription_plans = get_subscription_plan_details()
        current_subscription = subscription_plans.get(user.subscription_plan, subscription_plans['free'])
        remaining_subscription_days = user.get_remaining_subscription_days()
        is_subscription_expiring_soon = user.is_subscription_expiring_soon()

    except Service.DoesNotExist:
        service = None
        dashboard = {
            'appointments': [],
            'reviews': [],
            'offers': [],
            'average_rating': 0,
            'review_count': 0,
            'total_gross_earnings': 0,
            'total_commission_amount': 0,
            'total_net_earnings': 0,
            'pending_appointments': [],
            'approved_appointments': [],
            'completed_appointments': [],
            'rejected_appointments': [],
            'pending_count': 0,
            'approved_count': 0,
            'completed_count': 0,
            'rejected_count': 0,
        }
        offers_preview = []
        pending_appointments_preview = []
        reviews_preview = []
        user = None
        subscription_plans = get_subscription_plan_details()
        current_subscription = subscription_plans['free']
        remaining_subscription_days = 0
        is_subscription_expiring_soon = False

    return render(request, 'service_panel.html', {
        'service': service,
        'appointments': dashboard['appointments'],
        'pending_appointments': pending_appointments_preview,
        'approved_appointments': dashboard['approved_appointments'],
        'completed_appointments': dashboard['completed_appointments'],
        'rejected_appointments': dashboard['rejected_appointments'],
        'reviews': reviews_preview,
        'reviews_total_count': len(dashboard['reviews']),
        'average_rating': dashboard['average_rating'],
        'review_count': dashboard['review_count'],
        'offers': offers_preview,
        'offers_total_count': len(dashboard['offers']),
        'pending_preview_count': len(pending_appointments_preview),
        'pending_count': dashboard['pending_count'],
        'approved_count': dashboard['approved_count'],
        'completed_count': dashboard['completed_count'],
        'rejected_count': dashboard['rejected_count'],
        'total_earnings': dashboard['total_net_earnings'],
        'total_gross_earnings': dashboard['total_gross_earnings'],
        'total_commission_amount': dashboard['total_commission_amount'],
        'total_net_earnings': dashboard['total_net_earnings'],
        'commission_rate': int(COMMISSION_RATE * 100),
        'current_subscription': current_subscription,
        'subscription_end': user.subscription_end if user else None,
        'is_subscription_active': user.is_subscription_active if user else False,
        'remaining_subscription_days': remaining_subscription_days,
        'is_subscription_expiring_soon': is_subscription_expiring_soon,
    })


def service_profile_edit_page(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'service':
        return redirect('/')

    try:
        user = User.objects.get(id=user_id)
        refresh_user_subscription(user)
        service = Service.objects.get(user_id=user_id)
    except Service.DoesNotExist:
        return redirect('/service/panel/')

    success_key = request.GET.get('success')
    error_key = request.GET.get('error')

    if request.method == 'POST':
        service_name = (request.POST.get('service_name') or '').strip()
        owner_name = (request.POST.get('owner_name') or '').strip()
        phone = (request.POST.get('phone') or '').strip()
        city = (request.POST.get('city') or '').strip()
        district = (request.POST.get('district') or '').strip()
        address = (request.POST.get('address') or '').strip()
        description = (request.POST.get('description') or '').strip()
        working_hours = (request.POST.get('working_hours') or '').strip()
        iban = (request.POST.get('iban') or '').upper().replace(' ', '')
        service_image = request.FILES.get('service_image')

        if not all([service_name, owner_name, phone, city, district, address, description, working_hours, iban]):
            return redirect('/service/profile/edit/?error=missing')

        service.service_name = service_name
        service.owner_name = owner_name
        service.phone = phone
        service.city = city
        service.district = district
        service.address = address
        service.description = description
        service.working_hours = working_hours
        service.iban = iban

        if service_image:
            service.service_image = service_image

        service.save()

        user.full_name = owner_name
        user.phone = phone
        user.save(update_fields=['full_name', 'phone'])

        return redirect('/service/profile/edit/?success=updated')

    dashboard = get_service_dashboard_data(service)
    subscription_plans = get_subscription_plan_details()
    current_subscription = subscription_plans.get(user.subscription_plan, subscription_plans['free'])

    return render(request, 'service_profile_edit.html', {
        'service': service,
        'current_subscription': current_subscription,
        'review_count': dashboard['review_count'],
        'offers_total_count': len(dashboard['offers']),
        'pending_count': dashboard['pending_count'],
        'average_rating': dashboard['average_rating'],
        'success_key': success_key,
        'error_key': error_key,
    })
def service_offers_page(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'service':
        return redirect('/')

    try:
        user = User.objects.get(id=user_id)
        refresh_user_subscription(user)
        service = Service.objects.get(user_id=user_id)

        if request.method == 'POST':
            handled_response = handle_service_offer_forms(request, service, '/service/offers/')
            if handled_response:
                return handled_response

        offers_queryset = ServiceOffer.objects.filter(service=service).order_by('title')
        paginator = Paginator(offers_queryset, 12)
        page_number = request.GET.get('page')
        offers_page_obj = paginator.get_page(page_number)

        subscription_plans = get_subscription_plan_details()
        current_subscription = subscription_plans.get(user.subscription_plan, subscription_plans['free'])

    except Service.DoesNotExist:
        return redirect('/service/panel/')

    return render(request, 'service_offers.html', {
        'service': service,
        'offers_page_obj': offers_page_obj,
        'offers': offers_page_obj.object_list,
        'current_subscription': current_subscription,
    })

def service_appointments_page(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'service':
        return redirect('/')

    try:
        user = User.objects.get(id=user_id)
        refresh_user_subscription(user)
        service = Service.objects.get(user_id=user_id)
        dashboard = get_service_dashboard_data(service)
    except Service.DoesNotExist:
        return redirect('/service/panel/')

    return render(request, 'service_appointments.html', {
        'service': service,
        'appointments': dashboard['appointments'],
        'pending_appointments': dashboard['pending_appointments'],
        'approved_appointments': dashboard['approved_appointments'],
        'completed_appointments': dashboard['completed_appointments'],
        'rejected_appointments': dashboard['rejected_appointments'],
        'pending_count': dashboard['pending_count'],
        'approved_count': dashboard['approved_count'],
        'completed_count': dashboard['completed_count'],
        'rejected_count': dashboard['rejected_count'],
        'total_gross_earnings': dashboard['total_gross_earnings'],
        'total_commission_amount': dashboard['total_commission_amount'],
        'total_net_earnings': dashboard['total_net_earnings'],
        'commission_rate': int(COMMISSION_RATE * 100),
    })


def service_reviews_page(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'service':
        return redirect('/')

    try:
        user = User.objects.get(id=user_id)
        refresh_user_subscription(user)
        service = Service.objects.get(user_id=user_id)

        sort_value = request.GET.get('sort', 'newest')
        reviews_queryset = Review.objects.filter(service=service)

        if sort_value == 'oldest':
            reviews_queryset = reviews_queryset.order_by('created_at')
        else:
            sort_value = 'newest'
            reviews_queryset = reviews_queryset.order_by('-created_at')

        paginator = Paginator(reviews_queryset, 12)
        page_number = request.GET.get('page')
        reviews_page_obj = paginator.get_page(page_number)
    except Service.DoesNotExist:
        return redirect('/service/panel/')

    average_rating = reviews_queryset.aggregate(Avg('rating'))['rating__avg'] or 0
    review_count = reviews_queryset.count()

    return render(request, 'service_reviews.html', {
        'service': service,
        'reviews': reviews_page_obj.object_list,
        'reviews_page_obj': reviews_page_obj,
        'average_rating': average_rating,
        'review_count': review_count,
        'selected_sort': sort_value,
    })


def subscription_page(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'service':
        return redirect('/')

    try:
        user = User.objects.get(id=user_id)
        refresh_user_subscription(user)
    except User.DoesNotExist:
        return redirect('/login/')

    plans = get_subscription_plan_details()
    downgrade_warning = request.GET.get('downgrade_warning') == '1'
    success = request.GET.get('success')
    already_active = request.GET.get('already_active') == '1'

    plan_cards = []
    for plan_key, plan_data in plans.items():
        payable_amount = get_upgrade_payment_amount(user, plan_key)
        is_current = user.subscription_plan == plan_key
        is_paid_plan = plan_key in ['plus', 'pro']
        can_downgrade_directly = not (
            plan_key == 'free' and
            user.subscription_plan in ['plus', 'pro'] and
            user.is_subscription_active and
            user.subscription_end and
            user.subscription_end > timezone.now()
        )

        plan_cards.append({
            'key': plan_key,
            'name': plan_data['name'],
            'title': plan_data['title'],
            'price': plan_data['price'],
            'duration_days': plan_data['duration_days'],
            'badge': plan_data['badge'],
            'description': plan_data['description'],
            'features': plan_data['features'],
            'payable_amount': payable_amount,
            'is_current': is_current,
            'is_paid_plan': is_paid_plan,
            'can_downgrade_directly': can_downgrade_directly,
        })

    return render(request, 'subscription.html', {
        'plans': plans,
        'plan_cards': plan_cards,
        'current_plan': user.subscription_plan,
        'subscription_end': user.subscription_end,
        'is_subscription_active': user.is_subscription_active,
        'downgrade_warning': downgrade_warning,
        'already_active': already_active,
        'success': success,
    })


def activate_subscription(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'service':
        return redirect('/')

    if request.method != 'POST':
        return redirect('/subscription/')

    selected_plan = request.POST.get('plan')
    if selected_plan not in ['free', 'plus', 'pro']:
        return redirect('/subscription/')

    try:
        user = User.objects.get(id=user_id)
        refresh_user_subscription(user)
    except User.DoesNotExist:
        return redirect('/login/')

    if user.subscription_plan == selected_plan:
        return redirect('/subscription/?already_active=1')

    if selected_plan == 'free':
        if (
            user.subscription_plan in ['plus', 'pro'] and
            user.is_subscription_active and
            user.subscription_end and
            user.subscription_end > timezone.now()
        ):
            return redirect('/subscription/?downgrade_warning=1')

        previous_plan = user.subscription_plan
        previous_start = user.subscription_start
        previous_end = user.subscription_end

        user.subscription_plan = 'free'
        user.subscription_start = None
        user.subscription_end = None
        user.is_subscription_active = False
        user.save()

        create_subscription_history_record(
            user=user,
            previous_plan=previous_plan,
            new_plan='free',
            action_type='downgrade',
            paid_amount=0,
            subscription_start=previous_start,
            subscription_end=previous_end,
            note='Kullanıcı ücretsiz plana geçirildi.'
        )
        return redirect('/subscription/?success=free')

    payable_amount = get_upgrade_payment_amount(user, selected_plan)
    session_key = get_pending_subscription_session_key(user_id)

    request.session[session_key] = {
        'target_plan': selected_plan,
        'current_plan': user.subscription_plan,
        'payable_amount': payable_amount,
        'created_at': timezone.now().isoformat(),
    }
    request.session.modified = True

    return redirect('/subscription/payment/')


def subscription_payment_page(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'service':
        return redirect('/')

    try:
        user = User.objects.get(id=user_id)
        refresh_user_subscription(user)
    except User.DoesNotExist:
        return redirect('/login/')

    session_key = get_pending_subscription_session_key(user_id)
    pending_subscription = request.session.get(session_key)

    if not pending_subscription:
        return redirect('/subscription/')

    target_plan = pending_subscription.get('target_plan')

    if target_plan not in ['plus', 'pro']:
        request.session.pop(session_key, None)
        request.session.modified = True
        return redirect('/subscription/')

    previous_plan = user.subscription_plan
    previous_start = user.subscription_start
    previous_end = user.subscription_end
    subscription_preview = build_subscription_preview(user, target_plan)
    payment_details = calculate_commission_details(subscription_preview.payable_amount)

    if request.method == 'POST':
        if subscription_preview.keep_existing_end_date:
            user.subscription_plan = target_plan
            user.is_subscription_active = True
            user.save()
        else:
            user.activate_subscription(target_plan, duration_days=subscription_preview.duration_days)

        if previous_plan == 'free':
            action_type = 'new'
            note = f'Kullanıcı {target_plan} planını satın aldı.'
        elif previous_plan == target_plan:
            action_type = 'renew'
            note = f'Kullanıcı {target_plan} planını yeniledi.'
        else:
            action_type = 'upgrade'
            note = f'Kullanıcı {previous_plan} planından {target_plan} planına geçti.'

        create_subscription_history_record(
            user=user,
            previous_plan=previous_plan,
            new_plan=target_plan,
            action_type=action_type,
            paid_amount=subscription_preview.payable_amount,
            subscription_start=user.subscription_start,
            subscription_end=user.subscription_end,
            note=note
        )

        request.session.pop(session_key, None)
        request.session.modified = True
        return redirect(f'/subscription/?success={target_plan}')

    return render(request, 'subscription_payment.html', {
        'subscription_preview': subscription_preview,
        'payment_gross_amount': payment_details['gross_amount'],
        'payment_commission_rate': payment_details['commission_rate'],
        'payment_commission_amount': payment_details['commission_amount'],
        'payment_net_amount': payment_details['net_amount'],
        'previous_plan': previous_plan,
        'previous_start': previous_start,
        'previous_end': previous_end,
    })


def cancel_subscription_payment_draft(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id or user_role != 'service':
        return JsonResponse({'success': False}, status=403)

    session_key = get_pending_subscription_session_key(user_id)
    request.session.pop(session_key, None)
    request.session.modified = True
    return JsonResponse({'success': True})


def customer_subscription_page(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    try:
        user = User.objects.get(id=user_id)
        refresh_user_subscription(user)
    except User.DoesNotExist:
        return redirect('/login/')

    plans = get_customer_subscription_plan_details()
    success = request.GET.get('success')
    already_active = request.GET.get('already_active') == '1'

    plan_cards = []
    for plan_key, plan_data in plans.items():
        payable_amount = get_customer_upgrade_payment_amount(user, plan_key)
        is_current = user.subscription_plan == plan_key and (
            plan_key == 'free' or user.is_customer_plus_active()
        )

        plan_cards.append({
            'key': plan_key,
            'name': plan_data['name'],
            'title': plan_data['title'],
            'price': plan_data['price'],
            'duration_days': plan_data['duration_days'],
            'badge': plan_data['badge'],
            'description': plan_data['description'],
            'features': plan_data['features'],
            'payable_amount': payable_amount,
            'is_current': is_current,
        })

    current_plan = 'plus' if user.is_customer_plus_active() else 'free'

    return render(request, 'customer_subscription.html', {
        'plans': plans,
        'plan_cards': plan_cards,
        'current_plan': current_plan,
        'subscription_end': user.subscription_end if user.is_customer_plus_active() else None,
        'is_subscription_active': user.is_customer_plus_active(),
        'already_active': already_active,
        'success': success,
        'customer_has_ever_had_plus': user.customer_has_ever_had_plus,
    })


def activate_customer_subscription(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    if request.method != 'POST':
        return redirect('/customer/subscription/')

    selected_plan = request.POST.get('plan')

    if selected_plan not in ['free', 'plus']:
        return redirect('/customer/subscription/')

    try:
        user = User.objects.get(id=user_id)
        refresh_user_subscription(user)
    except User.DoesNotExist:
        return redirect('/login/')

    if selected_plan == 'free':
        return redirect('/customer/subscription/')

    if user.is_customer_plus_active():
        return redirect('/customer/subscription/?already_active=1')

    session_key = get_pending_customer_subscription_session_key(user_id)
    request.session[session_key] = {
        'target_plan': selected_plan,
        'current_plan': 'plus' if user.is_customer_plus_active() else 'free',
        'payable_amount': str(get_customer_upgrade_payment_amount(user, selected_plan)),
        'created_at': timezone.now().isoformat(),
    }
    request.session.modified = True

    return redirect('/customer/subscription/payment/')


def customer_subscription_payment_page(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    try:
        user = User.objects.get(id=user_id)
        refresh_user_subscription(user)
    except User.DoesNotExist:
        return redirect('/login/')

    session_key = get_pending_customer_subscription_session_key(user_id)
    pending_subscription = request.session.get(session_key)

    if not pending_subscription:
        return redirect('/customer/subscription/')

    target_plan = pending_subscription.get('target_plan')

    if target_plan != 'plus':
        request.session.pop(session_key, None)
        request.session.modified = True
        return redirect('/customer/subscription/')

    previous_plan = 'plus' if user.is_customer_plus_active() else 'free'
    previous_start = user.subscription_start
    previous_end = user.subscription_end
    customer_subscription_preview = build_customer_subscription_preview(user, target_plan)
    payment_details = calculate_commission_details(customer_subscription_preview.payable_amount)

    if request.method == 'POST':
        was_first_plus_purchase = not user.customer_has_ever_had_plus

        user.subscription_plan = 'plus'
        user.subscription_start = timezone.now()
        user.subscription_end = timezone.now() + timedelta(days=CUSTOMER_PLUS_DURATION_DAYS)
        user.is_subscription_active = True
        user.customer_has_ever_had_plus = True
        user.save()

        create_subscription_history_record(
            user=user,
            previous_plan=previous_plan,
            new_plan='plus',
            action_type='new' if previous_plan == 'free' else 'renew',
            paid_amount=customer_subscription_preview.payable_amount,
            subscription_start=user.subscription_start,
            subscription_end=user.subscription_end,
            note='Müşteri Plus aboneliği satın aldı.'
        )

        create_monthly_customer_percent_coupon_if_needed(user)
        if was_first_plus_purchase:
            create_welcome_free_maintenance_coupon_if_needed(user)

        request.session.pop(session_key, None)
        request.session.modified = True

        return redirect('/customer/subscription/?success=plus')

    return render(request, 'customer_subscription_payment.html', {
        'subscription_preview': customer_subscription_preview,
        'payment_gross_amount': payment_details['gross_amount'],
        'payment_commission_rate': payment_details['commission_rate'],
        'payment_commission_amount': payment_details['commission_amount'],
        'payment_net_amount': payment_details['net_amount'],
        'previous_plan': previous_plan,
        'previous_start': previous_start,
        'previous_end': previous_end,
        'customer_has_ever_had_plus': user.customer_has_ever_had_plus,
    })


def cancel_customer_subscription_payment_draft(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id or user_role != 'customer':
        return JsonResponse({'success': False}, status=403)

    session_key = get_pending_customer_subscription_session_key(user_id)
    request.session.pop(session_key, None)
    request.session.modified = True
    return JsonResponse({'success': True})


def service_detail(request, service_id):
    service = Service.objects.select_related('user').get(id=service_id)
    if service.user:
        refresh_user_subscription(service.user)

    show_all_reviews = request.GET.get('show_reviews') == 'all'
    sort_value = request.GET.get('sort', 'newest')
    rating_value = request.GET.get('rating', 'all')

    base_reviews_queryset = Review.objects.filter(service=service).select_related('customer')
    total_review_count = base_reviews_queryset.count()
    avg_rating = base_reviews_queryset.aggregate(Avg('rating'))['rating__avg'] or 0

    filtered_reviews_queryset = base_reviews_queryset

    if rating_value in ['1', '2', '3', '4', '5']:
        filtered_reviews_queryset = filtered_reviews_queryset.filter(rating=int(rating_value))
    else:
        rating_value = 'all'

    if sort_value == 'oldest':
        filtered_reviews_queryset = filtered_reviews_queryset.order_by('created_at')
    else:
        sort_value = 'newest'
        filtered_reviews_queryset = filtered_reviews_queryset.order_by('-created_at')

    reviews = filtered_reviews_queryset if show_all_reviews else filtered_reviews_queryset[:5]

    unread_notification_count = 0
    if request.session.get('user_role') == 'customer':
        user_id = request.session.get('user_id')
        if user_id:
            unread_notification_count = get_unread_notification_count(user_id)

    return render(request, 'service_detail.html', {
        'service': service,
        'reviews': reviews,
        'avg_rating': avg_rating,
        'total_review_count': total_review_count,
        'has_more_reviews': total_review_count > 5,
        'show_all_reviews': show_all_reviews,
        'selected_sort': sort_value,
        'selected_rating': rating_value,
        'unread_notification_count': unread_notification_count,
    })


def create_appointment(request, service_id):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    customer = User.objects.get(id=user_id)
    service = Service.objects.select_related('user').get(id=service_id)
    if service.user:
        refresh_user_subscription(service.user)

    offers = ServiceOffer.objects.filter(service=service).order_by('title')
    vehicles = CustomerVehicle.objects.filter(customer=customer, is_active=True).order_by('-created_at')

    if not vehicles.exists():
        return redirect('/customer/panel/')

    today = date.today()
    now = datetime.now()
    current_date = now.date()
    current_time_str = now.strftime('%H:%M')

    if service.working_hours:
        try:
            working_hours = service.working_hours.replace(' ', '')
            start_str, end_str = working_hours.split('-')

            start_time = datetime.strptime(start_str, '%H:%M')
            end_time = datetime.strptime(end_str, '%H:%M')

            for day_offset in range(7):
                slot_day = today + timedelta(days=day_offset)

                if slot_day.weekday() in [5, 6]:
                    continue

                current_time = start_time
                while current_time < end_time:
                    next_time = current_time + timedelta(hours=1)

                    if next_time <= end_time:
                        slot_label = f"{current_time.strftime('%H:%M')} - {next_time.strftime('%H:%M')}"
                        AvailableSlot.objects.get_or_create(
                            service=service,
                            slot_date=slot_day,
                            slot_time=slot_label,
                            defaults={'is_booked': False}
                        )

                    current_time = next_time
        except ValueError:
            pass

    all_slots = AvailableSlot.objects.filter(
        service=service,
        is_booked=False,
        slot_date__gte=today
    ).order_by('slot_date', 'slot_time')

    slots = []
    for slot in all_slots:
        if slot.slot_date.weekday() in [5, 6]:
            continue
        if slot.slot_date > current_date:
            slots.append(slot)
        elif slot.slot_date == current_date:
            start_hour = slot.slot_time.split('-')[0].strip()
            if start_hour > current_time_str:
                slots.append(slot)

    if request.method == 'POST':
        vehicle_id = request.POST.get('vehicle_id')
        offer_id = request.POST.get('offer_id')
        slot_id = request.POST.get('slot_id')
        note = request.POST.get('note', '').strip()

        if not vehicle_id:
            return render(request, 'create_appointment.html', {
                'service': service,
                'offers': offers,
                'slots': slots,
                'vehicles': vehicles,
                'error': 'Lütfen işlem yapılacak aracı seçin.',
                'unread_notification_count': get_unread_notification_count(user_id)
            })

        if not offer_id or not slot_id:
            return render(request, 'create_appointment.html', {
                'service': service,
                'offers': offers,
                'slots': slots,
                'vehicles': vehicles,
                'error': 'Lütfen hizmet ve müsait saat seçin.',
                'unread_notification_count': get_unread_notification_count(user_id)
            })

        try:
            selected_vehicle = CustomerVehicle.objects.get(id=vehicle_id, customer=customer, is_active=True)
            selected_offer = ServiceOffer.objects.get(id=offer_id, service=service)
            selected_slot = AvailableSlot.objects.get(id=slot_id, service=service, is_booked=False)
        except (CustomerVehicle.DoesNotExist, ServiceOffer.DoesNotExist, AvailableSlot.DoesNotExist):
            return render(request, 'create_appointment.html', {
                'service': service,
                'offers': offers,
                'slots': slots,
                'vehicles': vehicles,
                'error': 'Seçilen araç, hizmet veya saat artık uygun değil.',
                'unread_notification_count': get_unread_notification_count(user_id)
            })

        session_key = get_pending_payment_session_key(user_id, service.id)
        request.session[session_key] = {
            'service_id': service.id,
            'vehicle_id': selected_vehicle.id,
            'offer_id': selected_offer.id,
            'slot_id': selected_slot.id,
            'note': note,
        }
        request.session.modified = True

        return redirect(f'/payment/{service.id}/')

    return render(request, 'create_appointment.html', {
        'service': service,
        'offers': offers,
        'slots': slots,
        'vehicles': vehicles,
        'unread_notification_count': get_unread_notification_count(user_id)
    })


def update_appointment_status(request, appointment_id, status):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'service':
        return redirect('/')

    appointment = Appointment.objects.get(id=appointment_id)

    try:
        service = Service.objects.get(user_id=user_id)
    except Service.DoesNotExist:
        return redirect('/')

    if appointment.service != service:
        return redirect('/service/panel/')

    next_page = request.GET.get('next')
    referer = request.META.get('HTTP_REFERER', '')

    if status in ['approved', 'rejected', 'completed']:
        appointment.status = status
        appointment.save()

        if status == 'rejected':
            try:
                payment = Payment.objects.get(appointment=appointment)
                payment.payment_status = 'refunded'
                payment.save()
            except Payment.DoesNotExist:
                pass

            Notification.objects.create(
                user=appointment.customer,
                appointment=appointment,
                title='Randevu Reddedildi',
                message=f'{appointment.service.service_name} servisindeki randevunuz servis tarafından reddedildi ve ücretiniz iade edildi.'
            )

        elif status == 'approved':
            Notification.objects.create(
                user=appointment.customer,
                appointment=appointment,
                title='Randevu Onaylandı',
                message=f'{appointment.service.service_name} servisindeki randevunuz onaylandı.'
            )

        elif status == 'completed':
            Notification.objects.create(
                user=appointment.customer,
                appointment=appointment,
                title='Randevu Tamamlandı',
                message=f'{appointment.service.service_name} servisindeki randevunuz tamamlandı.'
            )

    if next_page == 'appointments' or '/service/appointments/' in referer:
        return redirect('/service/appointments/')
    return redirect('/service/panel/')


def add_review(request, appointment_id):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    try:
        appointment = Appointment.objects.get(id=appointment_id, customer_id=user_id)
    except Appointment.DoesNotExist:
        return redirect('/customer/panel/')

    if appointment.status != 'completed':
        return redirect('/customer/panel/')

    existing_review = Review.objects.filter(appointment=appointment).first()
    if existing_review:
        return redirect('/customer/panel/')

    if request.method == 'POST':
        customer = User.objects.get(id=user_id)
        rating = request.POST.get('rating')
        comment = request.POST.get('comment')

        if not rating or not comment:
            return render(request, 'add_review.html', {
                'appointment': appointment,
                'error': 'Lütfen tüm alanları doldurun.'
            })

        Review.objects.create(
            appointment=appointment,
            customer=customer,
            service=appointment.service,
            rating=rating,
            comment=comment
        )
        return redirect('/customer/panel/')

    return render(request, 'add_review.html', {'appointment': appointment})


def payment_page(request, appointment_id):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')
    if user_role != 'customer':
        return redirect('/')

    customer = User.objects.get(id=user_id)
    refresh_user_subscription(customer)

    if customer.is_customer_plus_active():
        create_monthly_customer_percent_coupon_if_needed(customer)
        create_welcome_free_maintenance_coupon_if_needed(customer)

    active_customer_coupons = CustomerCoupon.objects.filter(
        user=customer,
        is_active=True,
        is_used=False
    ).order_by('-created_at')

    service_id = appointment_id
    session_key = get_pending_payment_session_key(user_id, service_id)
    pending_payment_data = request.session.get(session_key)

    if pending_payment_data:
        try:
            service = Service.objects.select_related('user').get(id=pending_payment_data['service_id'])
            if service.user:
                refresh_user_subscription(service.user)

            selected_vehicle = CustomerVehicle.objects.get(
                id=pending_payment_data['vehicle_id'],
                customer=customer,
                is_active=True
            )
            selected_offer = ServiceOffer.objects.get(id=pending_payment_data['offer_id'], service=service)
            selected_slot = AvailableSlot.objects.get(id=pending_payment_data['slot_id'], service=service)
        except (Service.DoesNotExist, CustomerVehicle.DoesNotExist, ServiceOffer.DoesNotExist, AvailableSlot.DoesNotExist):
            request.session.pop(session_key, None)
            request.session.modified = True
            return redirect('/customer/panel/')

        if selected_slot.is_booked:
            request.session.pop(session_key, None)
            request.session.modified = True
            return redirect('/customer/panel/')

        appointment_preview = build_payment_preview(
            service=service,
            selected_offer=selected_offer,
            selected_slot=selected_slot,
            note=pending_payment_data.get('note', ''),
            vehicle=selected_vehicle
        )

        payment_details = calculate_commission_details(selected_offer.price)
        payment_error = None

        if request.method == 'POST':
            selected_slot = AvailableSlot.objects.filter(
                id=selected_slot.id,
                service=service,
                is_booked=False
            ).first()

            if not selected_slot:
                request.session.pop(session_key, None)
                request.session.modified = True
                return redirect('/customer/panel/')

            gross_amount = Decimal(str(selected_offer.price or 0))
            applied_coupon_code = (request.POST.get('applied_coupon_code') or '').strip().upper()

            applied_coupon = None
            discount_amount = Decimal('0.00')
            final_payment_amount = gross_amount
            coupon_title = ''
            coupon_type = ''
            coupon_note = ''

            if applied_coupon_code:
                coupon_result = validate_customer_coupon_for_payment(
                    user=customer,
                    coupon_code=applied_coupon_code,
                    offer_title=selected_offer.title,
                    gross_amount=gross_amount
                )

                if not coupon_result['success']:
                    payment_error = coupon_result['message']
                else:
                    applied_coupon = coupon_result['coupon']
                    discount_amount = coupon_result['discount_amount']
                    final_payment_amount = coupon_result['final_amount']
                    coupon_title = applied_coupon.title
                    coupon_type = applied_coupon.coupon_type
                    coupon_note = 'Kupon kullanılarak ödendi'

            if payment_error:
                return render(request, 'payment.html', {
                    'appointment': appointment_preview,
                    'payment_gross_amount': payment_details['gross_amount'],
                    'payment_commission_rate': payment_details['commission_rate'],
                    'payment_commission_amount': payment_details['commission_amount'],
                    'payment_net_amount': payment_details['net_amount'],
                    'pending_payment_service_id': service.id,
                    'unread_notification_count': get_unread_notification_count(user_id),
                    'customer_user': customer,
                    'active_customer_coupons': active_customer_coupons,
                    'payment_error': payment_error,
                })

            appointment = Appointment.objects.create(
                customer=customer,
                service=service,
                vehicle=selected_vehicle,
                selected_offer=selected_offer,
                selected_slot=selected_slot,
                appointment_date=selected_slot.slot_date,
                appointment_time=selected_slot.slot_time,
                service_type=selected_offer.title,
                note=pending_payment_data.get('note', ''),
                estimated_price=selected_offer.price,
                original_price=gross_amount,
                discount_amount=discount_amount,
                final_price=final_payment_amount,
                is_coupon_used=bool(applied_coupon),
                coupon_code=applied_coupon.code if applied_coupon else None,
                coupon_title=coupon_title if applied_coupon else None,
                coupon_type=coupon_type if applied_coupon else None,
                paid_with_coupon_note=coupon_note if applied_coupon else None,
                status='pending'
            )

            payment_method = 'card'
            if applied_coupon and final_payment_amount == Decimal('0.00'):
                payment_method = 'coupon'
            elif applied_coupon and final_payment_amount > Decimal('0.00'):
                payment_method = 'card_coupon'

            Payment.objects.create(
                appointment=appointment,
                amount=gross_amount,
                customer_paid_amount=final_payment_amount,
                coupon_discount_amount=discount_amount,
                platform_covered_amount=discount_amount if applied_coupon else Decimal('0.00'),
                is_coupon_used=bool(applied_coupon),
                coupon_code=applied_coupon.code if applied_coupon else None,
                coupon_title=coupon_title if applied_coupon else None,
                coupon_type=coupon_type if applied_coupon else None,
                coupon_usage_note='Kupon kullanılarak ödendi, servis tam ücret aldı' if applied_coupon else None,
                service_receives_full_amount=True,
                payment_status='paid',
                payment_method=payment_method
            )

            if applied_coupon:
                applied_coupon.mark_as_used()
                if applied_coupon.coupon_type == 'welcome_free_maintenance':
                    customer.customer_welcome_free_maintenance_used = True
                    customer.save(update_fields=['customer_welcome_free_maintenance_used'])

            selected_slot.is_booked = True
            selected_slot.save()

            request.session.pop(session_key, None)
            request.session.modified = True

            return redirect(f'/customer/panel/?payment=success&appointment_id={appointment.id}')

        return render(request, 'payment.html', {
            'appointment': appointment_preview,
            'payment_gross_amount': payment_details['gross_amount'],
            'payment_commission_rate': payment_details['commission_rate'],
            'payment_commission_amount': payment_details['commission_amount'],
            'payment_net_amount': payment_details['net_amount'],
            'pending_payment_service_id': service.id,
            'unread_notification_count': get_unread_notification_count(user_id),
            'customer_user': customer,
            'active_customer_coupons': active_customer_coupons,
            'payment_error': payment_error,
        })

    try:
        appointment = Appointment.objects.get(id=appointment_id)
    except Appointment.DoesNotExist:
        return redirect('/customer/panel/')

    if appointment.customer.id != user_id:
        return redirect('/customer/panel/')

    payment_details = calculate_commission_details(appointment.estimated_price)

    if request.method == 'POST':
        existing_payment = Payment.objects.filter(appointment=appointment, payment_status='paid').first()

        if not existing_payment:
            Payment.objects.create(
                appointment=appointment,
                amount=appointment.estimated_price,
                customer_paid_amount=appointment.estimated_price,
                coupon_discount_amount=Decimal('0.00'),
                platform_covered_amount=Decimal('0.00'),
                is_coupon_used=False,
                service_receives_full_amount=True,
                payment_status='paid',
                payment_method='card'
            )

        return redirect(f'/customer/panel/?payment=success&appointment_id={appointment.id}')

    return render(request, 'payment.html', {
        'appointment': appointment,
        'payment_gross_amount': payment_details['gross_amount'],
        'payment_commission_rate': payment_details['commission_rate'],
        'payment_commission_amount': payment_details['commission_amount'],
        'payment_net_amount': payment_details['net_amount'],
        'pending_payment_service_id': None,
        'unread_notification_count': get_unread_notification_count(user_id),
        'customer_user': customer,
        'active_customer_coupons': active_customer_coupons,
        'payment_error': None,
    })


def cancel_payment_draft(request, service_id):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id or user_role != 'customer':
        return JsonResponse({'success': False}, status=403)

    session_key = get_pending_payment_session_key(user_id, service_id)
    request.session.pop(session_key, None)
    request.session.modified = True
    return JsonResponse({'success': True})


def get_unread_notification_count(user_id):
    return Notification.objects.filter(user_id=user_id, is_read=False).count()


def logout_view(request):
    request.session.flush()
    return redirect('/')


def all_services(request):
    services = get_services_queryset()
    return render(request, 'all_services.html', {'services': services})


def services_info(request):
    return render(request, 'services_info.html')


def mark_notifications_read(request):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id or user_role != 'customer':
        return JsonResponse({'success': False}, status=403)

    Notification.objects.filter(user_id=user_id, is_read=False).update(is_read=True)
    return JsonResponse({'success': True})


def delete_appointment(request, appointment_id):
    user_id = request.session.get('user_id')
    user_role = request.session.get('user_role')

    if not user_id:
        return redirect('/login/')

    if request.method != 'POST':
        if user_role == 'customer':
            return redirect('/customer/appointments/')
        if user_role == 'service':
            return redirect('/service/appointments/')
        return redirect('/')

    try:
        appointment = Appointment.objects.get(id=appointment_id)
    except Appointment.DoesNotExist:
        if user_role == 'customer':
            return redirect('/customer/appointments/')
        if user_role == 'service':
            return redirect('/service/appointments/')
        return redirect('/')

    if appointment.status not in ['completed', 'rejected']:
        if user_role == 'customer':
            return redirect('/customer/appointments/')
        if user_role == 'service':
            return redirect('/service/appointments/')
        return redirect('/')

    if user_role == 'customer':
        if appointment.customer.id != user_id:
            return redirect('/customer/appointments/')
        appointment.hide_from_customer()
        return redirect('/customer/appointments/')

    if user_role == 'service':
        try:
            service = Service.objects.get(user_id=user_id)
        except Service.DoesNotExist:
            return redirect('/')

        if appointment.service != service:
            return redirect('/service/appointments/')

        appointment.hide_from_service()
        return redirect('/service/appointments/')

    return redirect('/')