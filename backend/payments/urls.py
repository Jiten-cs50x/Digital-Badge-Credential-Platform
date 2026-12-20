from django.urls import path

from .views import MyPaymentsView, PaymentSubmissionCreateView

urlpatterns = [
    path("payments/mine/", MyPaymentsView.as_view(), name="my-payments"),
    path(
        "payments/<uuid:payment_id>/submissions/",
        PaymentSubmissionCreateView.as_view(),
        name="payment-submission-create",
    ),
]
