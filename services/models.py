from django.db import models
from accounts.models import User


class Service(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    service_name = models.CharField(max_length=150)
    owner_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20)
    city = models.CharField(max_length=100)
    district = models.CharField(max_length=100)
    address = models.TextField()
    description = models.TextField()
    working_hours = models.CharField(max_length=100)
    price_range = models.CharField(max_length=100)
    iban = models.CharField(max_length=34, blank=True, null=True)
    service_image = models.ImageField(upload_to='service_images/', null=True, blank=True)
    average_rating = models.DecimalField(max_digits=3, decimal_places=2, default=0)
    is_approved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.service_name