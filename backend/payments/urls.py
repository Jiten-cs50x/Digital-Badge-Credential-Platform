from django.urls import path

from .views import (
    AccountsPaymentQueueView,
    MyPaymentsView,
    PaymentReceiptView,
    PaymentSubmissionCreateView,
    PaymentSubmissionReviewView,
)


urlpatterns = [
    path("payments/review-queue/", AccountsPaymentQueueView.as_view(), name="accounts-payment-review-queue"),
    path(
        "payments/submissions/<uuid:submission_id>/review/",
        PaymentSubmissionReviewView.as_view(),
        name="payment-submission-review",
    ),
    path(
        "payments/submissions/<uuid:submission_id>/receipt/",
        PaymentReceiptView.as_view(),
        name="payment-submission-receipt",
    ),
    path("payments/mine/", MyPaymentsView.as_view(), name="my-payments"),
    path(
        "payments/<uuid:payment_id>/submissions/",
        PaymentSubmissionCreateView.as_view(),
        name="payment-submission-create",
    ),
]
