from django.db import models
from django.utils import timezone
from datetime import timedelta
from django.db import models
from django.utils import timezone
from datetime import timedelta
from decimal import Decimal
import random
import string

def generate_random_coupon_code():
    letters = ''.join(random.choices(string.ascii_uppercase, k=2))
    numbers = ''.join(random.choices(string.digits, k=4))
    return f"{letters}{numbers}"


class User(models.Model):
    ROLE_CHOICES = [
        ('customer', 'Müşteri'),
        ('service', 'Servis'),
        ('admin', 'Admin'),
    ]

    SUBSCRIPTION_CHOICES = [
        ('free', 'Temel / Ücretsiz'),
        ('plus', 'Plus'),
        ('pro', 'Pro'),
    ]

    full_name = models.CharField(max_length=150)
    email = models.EmailField(unique=True)
    password = models.CharField(max_length=255)
    phone = models.CharField(max_length=20)
    address = models.TextField(blank=True, null=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    subscription_plan = models.CharField(
        max_length=20,
        choices=SUBSCRIPTION_CHOICES,
        default='free'
    )
    subscription_start = models.DateTimeField(null=True, blank=True)
    subscription_end = models.DateTimeField(null=True, blank=True)
    is_subscription_active = models.BooleanField(default=False)

    # Müşteri Plus sistemi için ek alanlar
    customer_has_ever_had_plus = models.BooleanField(default=False)
    customer_welcome_free_maintenance_used = models.BooleanField(default=False)
    customer_last_monthly_coupon_date = models.DateField(null=True, blank=True)

    def activate_subscription(self, plan_name, duration_days=30):
        self.subscription_plan = plan_name
        self.subscription_start = timezone.now()
        self.subscription_end = timezone.now() + timedelta(days=duration_days)
        self.is_subscription_active = True

        if self.role == 'customer' and plan_name == 'plus':
            self.customer_has_ever_had_plus = True

        self.save()

    def check_subscription_status(self):
        if self.subscription_end and self.subscription_end < timezone.now():
            self.subscription_plan = 'free'
            self.subscription_start = None
            self.subscription_end = None
            self.is_subscription_active = False
            self.save()

    def get_remaining_subscription_days(self):
        if self.is_subscription_active and self.subscription_end:
            remaining_time = self.subscription_end - timezone.now()
            if remaining_time.total_seconds() > 0:
                return remaining_time.days + (1 if remaining_time.seconds > 0 else 0)
        return 0

    def is_subscription_expiring_soon(self, days=3):
        remaining_days = self.get_remaining_subscription_days()
        return self.is_subscription_active and 0 < remaining_days <= days

    def is_customer_plus_active(self):
        return (
            self.role == 'customer' and
            self.subscription_plan == 'plus' and
            self.is_subscription_active and
            self.subscription_end and
            self.subscription_end > timezone.now()
        )

    def can_use_customer_coupons(self):
        return self.is_customer_plus_active()

    def has_used_welcome_free_maintenance(self):
        return self.customer_welcome_free_maintenance_used

    def __str__(self):
        return f"{self.full_name} - {self.role}"
    def activate_subscription(self, plan_name, duration_days=30):
        self.subscription_plan = plan_name
        self.subscription_start = timezone.now()
        self.subscription_end = timezone.now() + timedelta(days=duration_days)
        self.is_subscription_active = True

        if self.role == 'customer' and plan_name == 'plus':
            self.customer_has_ever_had_plus = True

        self.save()

    def check_subscription_status(self):
        if self.subscription_end and self.subscription_end < timezone.now():
            self.subscription_plan = 'free'
            self.subscription_start = None
            self.subscription_end = None
            self.is_subscription_active = False
            self.save()

    def get_remaining_subscription_days(self):
        if self.is_subscription_active and self.subscription_end:
            remaining_time = self.subscription_end - timezone.now()
            if remaining_time.total_seconds() > 0:
                return remaining_time.days + (1 if remaining_time.seconds > 0 else 0)
        return 0

    def is_subscription_expiring_soon(self, days=3):
        remaining_days = self.get_remaining_subscription_days()
        return self.is_subscription_active and 0 < remaining_days <= days

    def is_customer_plus_active(self):
        return (
            self.role == 'customer' and
            self.subscription_plan == 'plus' and
            self.is_subscription_active and
            self.subscription_end and
            self.subscription_end > timezone.now()
        )

    def can_use_customer_coupons(self):
        return self.is_customer_plus_active()

    def has_used_welcome_free_maintenance(self):
        return self.customer_welcome_free_maintenance_used

    def __str__(self):
        return f"{self.full_name} - {self.role}"


class SubscriptionHistory(models.Model):
    ACTION_CHOICES = [
        ('new', 'Yeni Abonelik'),
        ('upgrade', 'Yükseltme'),
        ('renew', 'Yenileme'),
        ('downgrade', 'Düşürme'),
        ('expired', 'Süre Doldu'),
    ]

    PLAN_CHOICES = [
        ('free', 'Temel / Ücretsiz'),
        ('plus', 'Plus'),
        ('pro', 'Pro'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='subscription_history')
    previous_plan = models.CharField(max_length=20, choices=PLAN_CHOICES, null=True, blank=True)
    new_plan = models.CharField(max_length=20, choices=PLAN_CHOICES)
    action_type = models.CharField(max_length=20, choices=ACTION_CHOICES)
    paid_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    subscription_start = models.DateTimeField(null=True, blank=True)
    subscription_end = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Abonelik Geçmişi'
        verbose_name_plural = 'Abonelik Geçmişi'

    def __str__(self):
        return f"{self.user.full_name} - {self.previous_plan} -> {self.new_plan}"


class CustomerCoupon(models.Model):
    COUPON_TYPE_CHOICES = [
        ('welcome_free_maintenance', 'İlk Plus Hediyesi - Ücretsiz Periyodik Bakım'),
        ('monthly_percent_50', 'Aylık %50 İndirim Kuponu'),
        ('spending_reward', 'Harcadıkça Kazan Kuponu'),
    ]

    DISCOUNT_TYPE_CHOICES = [
        ('free_service', 'Ücretsiz Hizmet'),
        ('percentage', 'Yüzde İndirim'),
        ('fixed_amount', 'Sabit Tutar İndirimi'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='customer_coupons')
    code = models.CharField(max_length=6, unique=True, blank=True)
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True, null=True)

    coupon_type = models.CharField(max_length=40, choices=COUPON_TYPE_CHOICES)
    discount_type = models.CharField(max_length=20, choices=DISCOUNT_TYPE_CHOICES)

    percentage_value = models.PositiveIntegerField(default=0)
    fixed_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    max_order_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    # Sadece ücretsiz periyodik bakım kuponu için
    only_for_service_title = models.CharField(max_length=150, blank=True, null=True)

    is_active = models.BooleanField(default=True)
    is_used = models.BooleanField(default=False)
    used_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Müşteri Kuponu'
        verbose_name_plural = 'Müşteri Kuponları'

    def save(self, *args, **kwargs):
        if not self.code:
            code = generate_random_coupon_code()
            while CustomerCoupon.objects.filter(code=code).exists():
                code = generate_random_coupon_code()
            self.code = code

        super().save(*args, **kwargs)

    def is_valid(self):
        if not self.is_active or self.is_used:
            return False

        if self.expires_at and self.expires_at < timezone.now():
            return False

        if not self.user.can_use_customer_coupons():
            return False

        return True

    def is_monthly_percent_coupon(self):
        return self.coupon_type == 'monthly_percent_50'

    def is_welcome_free_maintenance_coupon(self):
        return self.coupon_type == 'welcome_free_maintenance'

    def is_spending_reward_coupon(self):
        return self.coupon_type == 'spending_reward'

    def mark_as_used(self):
        self.is_used = True
        self.is_active = False
        self.used_at = timezone.now()
        self.save()

    def __str__(self):
        return f"{self.user.full_name} - {self.code} - {self.title}"


class MonthlyCustomerSpending(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='monthly_spending_progress')
    year = models.PositiveIntegerField()
    month = models.PositiveIntegerField()

    total_spent = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    reward_500_claimed = models.BooleanField(default=False)
    reward_750_claimed = models.BooleanField(default=False)
    reward_1250_claimed = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('user', 'year', 'month')
        ordering = ['-year', '-month']
        verbose_name = 'Aylık Müşteri Harcama İlerlemesi'
        verbose_name_plural = 'Aylık Müşteri Harcama İlerlemeleri'

    def get_current_level(self):
        total = self.total_spent or Decimal('0.00')

        if total >= Decimal('1250.00'):
            return 3
        if total >= Decimal('750.00'):
            return 2
        if total >= Decimal('500.00'):
            return 1
        return 0

    def get_remaining_for_next_target(self):
        total = self.total_spent or Decimal('0.00')

        if total < Decimal('500.00'):
            return Decimal('500.00') - total
        if total < Decimal('750.00'):
            return Decimal('750.00') - total
        if total < Decimal('1250.00'):
            return Decimal('1250.00') - total

        return Decimal('0.00')

    def __str__(self):
        return f"{self.user.full_name} - {self.month}/{self.year} - {self.total_spent} TL"