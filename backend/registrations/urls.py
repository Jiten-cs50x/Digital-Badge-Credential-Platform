from rest_framework.routers import DefaultRouter

from .views import RegistrationViewSet, TeamViewSet


router = DefaultRouter()
router.register("registrations", RegistrationViewSet, basename="registration")
router.register("teams", TeamViewSet, basename="team")

urlpatterns = router.urls
