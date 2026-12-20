from django.contrib import admin

from .models import EventPaymentConfig, Payment, PaymentAuditLog, PaymentSubmission


admin.site.register(EventPaymentConfig)
admin.site.register(Payment)
admin.site.register(PaymentSubmission)
admin.site.register(PaymentAuditLog)
