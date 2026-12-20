from django.urls import path

from .views import (\n    AccountsPaymentQueueView,\n    MyPaymentsView,\n    PaymentReceiptView,\n    PaymentSubmissionCreateView,\n    PaymentSubmissionReviewView,\n)

urlpatterns = [\n    path("payments/review-queue/", AccountsPaymentQueueView.as_view(), name="accounts-payment-review-queue"),\n    path("payments/submissions/<uuid:submission_id>/review/", PaymentSubmissionReviewView.as_view(), name="payment-submission-review"),\n    path("payments/submissions/<uuid:submission_id>/receipt/", PaymentReceiptView.as_view(), name="payment-submission-receipt"),
    path("payments/mine/", MyPaymentsView.as_view(), name="my-payments"),
    path(
        "payments/<uuid:payment_id>/submissions/",
        PaymentSubmissionCreateView.as_view(),
        name="payment-submission-create",
    ),
]
