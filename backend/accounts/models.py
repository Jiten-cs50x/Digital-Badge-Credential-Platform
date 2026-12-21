
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class UserManager(BaseUserManager):
    """Create users using email instead of username."""

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")

        email = self.normalize_email(email)

        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)

        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("role", User.Role.SUPER_ADMIN)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")

        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):

    class Role(models.TextChoices):
        SUPER_ADMIN = "SUPER_ADMIN", "Super Admin"
        ADMIN = "ADMIN", "Admin"
        ACCOUNTS = "ACCOUNTS", "Accounts"
        STUDENT = "STUDENT", "Student"

    username = None

    email = models.EmailField(unique=True)

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.STUDENT,
    )
    # Existing/admin-created accounts remain verified by default.
    is_email_verified = models.BooleanField(default=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    def __str__(self):
        return f"{self.email} ({self.role})"


class UserRoleChange(models.Model):
    """Immutable audit record for privileged account role changes."""

    actor = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="role_changes_made",
    )
    target = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="role_changes_received",
    )
    previous_role = models.CharField(max_length=20, choices=User.Role.choices)
    new_role = models.CharField(max_length=20, choices=User.Role.choices)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at"]

    def __str__(self):
        return f"{self.target.email}: {self.previous_role} -> {self.new_role}"


# Module-level alias for stable API schema enum naming.
UserRoleChoices = User.Role
