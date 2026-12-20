from django.urls import path

from notifications.views import ProcessOutboundEmailsView

urlpatterns = [
    path(
        "internal/process-outbound-emails/",
        ProcessOutboundEmailsView.as_view(),
        name="process-outbound-emails",
    ),
]
