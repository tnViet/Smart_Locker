from django.urls import include, path
from payments import views as payment_views

urlpatterns = [
    path("P/<str:pay_code>", payment_views.bank_transfer_page),
    path("p/<str:pay_code>", payment_views.bank_transfer_page),
    path("api/v1/", include("devices.urls")),
    path("api/v1/", include("lockers.urls")),
    path("api/v1/", include("payments.urls")),
    path("api/v1/", include("dashboard.urls")),
]

handler404 = "config.common.not_found"
handler500 = "config.common.server_error"
