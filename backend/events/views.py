
from rest_framework import viewsets
from rest_framework.permissions import AllowAny

from .models import Event
from .permissions import IsPlatformAdminOrReadOnly
from .serializers import EventSerializer


class EventViewSet(viewsets.ModelViewSet):

    serializer_class = EventSerializer
    permission_classes = [IsPlatformAdminOrReadOnly]
    lookup_field = "slug"
    http_method_names = [
        "get",
        "post",
        "patch",
        "head",
        "options",
    ]

    def get_queryset(self):
        queryset = Event.objects.select_related("created_by")

        user = self.request.user

        if user.is_authenticated and user.role in [
            "SUPER_ADMIN",
            "ADMIN",
        ]:
            return queryset

        return queryset.filter(status=Event.Status.PUBLISHED)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)
