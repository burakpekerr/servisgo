from django.db import models
from decimal import Decimal
from django.utils import timezone
from accounts.models import User
from services.models import Service


class ServiceOffer(models.Model):
    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name='offers')
    title = models.CharField(max_length=100)
    price = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self):
        return f"{self.service.service_name} - {self.title} - {self.price} TL"


class AvailableSlot(models.Model):
    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name='slots')
    slot_date = models.DateField()
    slot_time = models.CharField(max_length=20)
    is_booked = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.service.service_name} - {self.slot_date} {self.slot_time}"


class CustomerVehicle(models.Model):
    FUEL_TYPE_CHOICES = [
        ('benzin', 'Benzin'),
        ('dizel', 'Dizel'),
        ('lpg', 'LPG'),
        ('hibrit', 'Hibrit'),
        ('elektrik', 'Elektrik'),
        ('diger', 'Diğer'),
    ]

    customer = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='vehicles',
        limit_choices_to={'role': 'customer'}
    )

    brand = models.CharField(max_length=100)
    model = models.CharField(max_length=100)
    year = models.PositiveIntegerField()
    plate = models.CharField(max_length=20)
    fuel_type = models.CharField(max_length=20, choices=FUEL_TYPE_CHOICES, default='benzin')
    engine_type = models.CharField(max_length=50, blank=True, null=True)
    mileage = models.PositiveIntegerField(default=0)

    color = models.CharField(max_length=50, blank=True, null=True)
    note = models.TextField(blank=True, null=True)

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Müşteri Aracı'
        verbose_name_plural = 'Müşteri Araçları'

    def get_display_name(self):
        return f"{self.brand} {self.model} - {self.plate}"

    def get_formatted_mileage(self):
        try:
            return f"{int(self.mileage):,}".replace(',', '.')
        except (TypeError, ValueError):
            return "0"

    def get_formatted_fuel_type(self):
        return self.get_fuel_type_display()

    def __str__(self):
        return f"{self.customer.full_name} - {self.brand} {self.model} - {self.plate}"


class Appointment(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Bekliyor'),
        ('approved', 'Onaylandı'),
        ('completed', 'Tamamlandı'),
        ('rejected', 'Reddedildi'),
    ]

    customer = models.ForeignKey(User, on_delete=models.CASCADE)
    service = models.ForeignKey(Service, on_delete=models.CASCADE)
    vehicle = models.ForeignKey(
        CustomerVehicle,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='appointments'
    )

    selected_offer = models.ForeignKey('ServiceOffer', on_delete=models.SET_NULL, null=True, blank=True)
    selected_slot = models.ForeignKey('AvailableSlot', on_delete=models.SET_NULL, null=True, blank=True)

    appointment_date = models.DateField()
    appointment_time = models.CharField(max_length=50)
    service_type = models.CharField(max_length=255)
    note = models.TextField(blank=True, null=True)

    estimated_price = models.DecimalField(max_digits=10, decimal_places=2)

    original_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    final_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    is_coupon_used = models.BooleanField(default=False)
    coupon_code = models.CharField(max_length=50, blank=True, null=True)
    coupon_title = models.CharField(max_length=150, blank=True, null=True)
    coupon_type = models.CharField(max_length=50, blank=True, null=True)

    paid_with_coupon_note = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text='Örn: Kupon kullanılarak ödendi'
    )

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')

    # müşteri görünürlüğü için soft delete alanları
    is_visible_to_customer = models.BooleanField(default=True)
    deleted_by_customer_at = models.DateTimeField(blank=True, null=True)

    # servis görünürlüğü için soft delete alanları
    is_visible_to_service = models.BooleanField(default=True)
    deleted_by_service_at = models.DateTimeField(blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.original_price or self.original_price == Decimal('0.00'):
            self.original_price = self.estimated_price or Decimal('0.00')

        if self.final_price == Decimal('0.00') and self.original_price:
            calculated_final = self.original_price - (self.discount_amount or Decimal('0.00'))
            if calculated_final < Decimal('0.00'):
                calculated_final = Decimal('0.00')
            self.final_price = calculated_final

        super().save(*args, **kwargs)

    def get_discounted_amount(self):
        return self.discount_amount or Decimal('0.00')

    def get_customer_paid_amount(self):
        return self.final_price or Decimal('0.00')

    def get_service_gross_amount(self):
        return self.original_price or self.estimated_price or Decimal('0.00')

    def get_vehicle_display(self):
        if not self.vehicle:
            return 'Araç bilgisi yok'
        return f"{self.vehicle.brand} {self.vehicle.model} - {self.vehicle.plate}"

    def get_vehicle_identity_display(self):
        if not self.vehicle:
            return 'Araç bilgisi bulunmuyor'

        name = ' '.join(
            part for part in [self.vehicle.brand, self.vehicle.model] if part
        ).strip()

        if self.vehicle.year:
            name = f"{name} ({self.vehicle.year})" if name else str(self.vehicle.year)

        if self.vehicle.plate:
            return f"{name} - {self.vehicle.plate}" if name else self.vehicle.plate

        return name or 'Araç bilgisi bulunmuyor'

    def get_vehicle_specs_display(self):
        if not self.vehicle:
            return ''

        specs = []

        if self.vehicle.fuel_type:
            specs.append(self.vehicle.get_formatted_fuel_type())

        if self.vehicle.engine_type:
            specs.append(self.vehicle.engine_type)

        if self.vehicle.mileage is not None:
            specs.append(f"{self.vehicle.get_formatted_mileage()} km")

        if self.vehicle.color:
            specs.append(self.vehicle.color)

        return ' • '.join(specs)

    def hide_from_customer(self):
        self.is_visible_to_customer = False
        self.deleted_by_customer_at = timezone.now()
        self.save(update_fields=['is_visible_to_customer', 'deleted_by_customer_at'])

    def show_for_customer(self):
        self.is_visible_to_customer = True
        self.deleted_by_customer_at = None
        self.save(update_fields=['is_visible_to_customer', 'deleted_by_customer_at'])

    def hide_from_service(self):
        self.is_visible_to_service = False
        self.deleted_by_service_at = timezone.now()
        self.save(update_fields=['is_visible_to_service', 'deleted_by_service_at'])

    def show_for_service(self):
        self.is_visible_to_service = True
        self.deleted_by_service_at = None
        self.save(update_fields=['is_visible_to_service', 'deleted_by_service_at'])

    def __str__(self):
        return f"{self.customer.full_name} - {self.service.service_name}"


class Review(models.Model):
    appointment = models.OneToOneField(Appointment, on_delete=models.CASCADE, null=True, blank=True)
    customer = models.ForeignKey(User, on_delete=models.CASCADE)
    service = models.ForeignKey(Service, on_delete=models.CASCADE)
    rating = models.IntegerField()
    comment = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.customer.full_name} - {self.service.service_name} - {self.rating}"


class Payment(models.Model):
    PAYMENT_STATUS_CHOICES = [
        ('paid', 'Ödendi'),
        ('unpaid', 'Ödenmedi'),
        ('refunded', 'İade Edildi'),
    ]

    PAYMENT_METHOD_CHOICES = [
        ('card', 'Kart'),
        ('coupon', 'Kupon'),
        ('card_coupon', 'Kart + Kupon'),
    ]

    appointment = models.OneToOneField(Appointment, on_delete=models.CASCADE)

    amount = models.DecimalField(max_digits=10, decimal_places=2)
    customer_paid_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    coupon_discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    platform_covered_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    is_coupon_used = models.BooleanField(default=False)
    coupon_code = models.CharField(max_length=50, blank=True, null=True)
    coupon_title = models.CharField(max_length=150, blank=True, null=True)
    coupon_type = models.CharField(max_length=50, blank=True, null=True)

    coupon_usage_note = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text='Örn: Kupon kullanılarak ödendi, servis tam ücret aldı'
    )

    service_receives_full_amount = models.BooleanField(default=True)

    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default='paid')
    payment_method = models.CharField(max_length=50, choices=PAYMENT_METHOD_CHOICES, default='card')
    paid_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.is_coupon_used:
            self.platform_covered_amount = self.coupon_discount_amount or Decimal('0.00')

        if self.customer_paid_amount is None:
            self.customer_paid_amount = Decimal('0.00')

        super().save(*args, **kwargs)

    def get_total_discount_amount(self):
        return self.coupon_discount_amount or Decimal('0.00')

    def get_customer_payment_amount(self):
        return self.customer_paid_amount or Decimal('0.00')

    def get_service_receivable_amount(self):
        return self.amount or Decimal('0.00')

    def __str__(self):
        return f"{self.appointment.id} - {self.payment_status}"


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    appointment = models.ForeignKey(Appointment, on_delete=models.CASCADE, null=True, blank=True)
    title = models.CharField(max_length=200)
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.full_name} - {self.title}"