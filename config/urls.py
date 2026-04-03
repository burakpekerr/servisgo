from django.contrib import admin
from django.urls import path
from django.conf import settings
from django.conf.urls.static import static

from accounts.views import (
    home,
    register_choice,
    customer_register,
    service_register,
    login_view,
    logout_view,
    forgot_password_view,
    reset_password_view,
    customer_panel,
    customer_profile_edit_page,
    service_panel,
    service_profile_edit_page,
    service_offers_page,
    service_appointments_page,
    service_reviews_page,
    subscription_page,
    activate_subscription,
    subscription_payment_page,
    cancel_subscription_payment_draft,
    service_detail,
    create_appointment,
    update_appointment_status,
    delete_appointment,
    add_review,
    payment_page,
    cancel_payment_draft,
    all_services,
    services_info,
    mark_notifications_read,

    # müşteri abonelik sistemi
    customer_subscription_page,
    activate_customer_subscription,
    customer_subscription_payment_page,
    cancel_customer_subscription_payment_draft,

    # müşteri paneli daha fazla gör sayfaları
    customer_coupons_page,
    customer_appointments_page,
    customer_services_page,

    # müşteri kupon silme
    delete_customer_coupon,

    # müşteri araç sistemi
    customer_vehicles_page,
    add_customer_vehicle,
    delete_customer_vehicle,
    customer_vehicle_edit_page,
    update_customer_vehicle,
)

urlpatterns = [
    path('admin/', admin.site.urls),

    path('', home, name='home'),

    path('register/', register_choice, name='register_choice'),
    path('register/customer/', customer_register, name='customer_register'),
    path('register/service/', service_register, name='service_register'),

    path('login/', login_view, name='login'),
    path('logout/', logout_view, name='logout'),

    path('forgot-password/', forgot_password_view, name='forgot_password'),
    path('reset-password/', reset_password_view, name='reset_password'),

    path('customer/panel/', customer_panel, name='customer_panel'),
    path('customer/profile/edit/', customer_profile_edit_page, name='customer_profile_edit_page'),

    path('service/panel/', service_panel, name='service_panel'),
    path('service/profile/edit/', service_profile_edit_page, name='service_profile_edit_page'),
    path('service/offers/', service_offers_page, name='service_offers_page'),
    path('service/appointments/', service_appointments_page, name='service_appointments_page'),
    path('service/reviews/', service_reviews_page, name='service_reviews_page'),

    # servis abonelik sistemi
    path('subscription/', subscription_page, name='subscription_page'),
    path('subscription/activate/', activate_subscription, name='activate_subscription'),
    path('subscription/payment/', subscription_payment_page, name='subscription_payment_page'),
    path('subscription/payment/cancel/', cancel_subscription_payment_draft, name='cancel_subscription_payment_draft'),

    # müşteri abonelik sistemi
    path('customer/subscription/', customer_subscription_page, name='customer_subscription_page'),
    path('customer/subscription/activate/', activate_customer_subscription, name='activate_customer_subscription'),
    path('customer/subscription/payment/', customer_subscription_payment_page, name='customer_subscription_payment_page'),
    path('customer/subscription/payment/cancel/', cancel_customer_subscription_payment_draft, name='cancel_customer_subscription_payment_draft'),

    # müşteri paneli daha fazla gör sayfaları
    path('customer/coupons/', customer_coupons_page, name='customer_coupons_page'),
    path('customer/appointments/', customer_appointments_page, name='customer_appointments_page'),
    path('customer/services/', customer_services_page, name='customer_services_page'),

    # müşteri araç sistemi
    path('customer/vehicles/', customer_vehicles_page, name='customer_vehicles_page'),
    path('customer/vehicles/add/', add_customer_vehicle, name='add_customer_vehicle'),
    path('customer/vehicles/edit/<int:vehicle_id>/', customer_vehicle_edit_page, name='customer_vehicle_edit_page'),
    path('customer/vehicles/update/<int:vehicle_id>/', update_customer_vehicle, name='update_customer_vehicle'),
    path('customer/vehicles/delete/<int:vehicle_id>/', delete_customer_vehicle, name='delete_customer_vehicle'),

    # müşteri kupon silme
    path('customer/coupon/delete/<int:coupon_id>/', delete_customer_coupon, name='delete_customer_coupon'),

    path('service/<int:service_id>/', service_detail, name='service_detail'),

    path('appointment/create/<int:service_id>/', create_appointment, name='create_appointment'),
    path('appointment/update/<int:appointment_id>/<str:status>/', update_appointment_status, name='update_appointment_status'),
    path('appointment/delete/<int:appointment_id>/', delete_appointment, name='delete_appointment'),

    path('review/add/<int:appointment_id>/', add_review, name='add_review'),

    path('payment/<int:appointment_id>/', payment_page, name='payment_page'),
    path('payment/cancel/<int:service_id>/', cancel_payment_draft, name='cancel_payment_draft'),

    path('services/', all_services, name='all_services'),
    path('services-info/', services_info, name='services_info'),

    path('mark-notifications-read/', mark_notifications_read, name='mark_notifications_read'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)