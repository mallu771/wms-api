import re

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import Role, User

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
ASSIGNABLE_ROLES = [Role.AUDITOR, Role.TECHNICIAN]
PASSWORD_MIN, PASSWORD_MAX = 12, 128


def check_password_policy(password: str, user: User) -> None:
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        raise serializers.ValidationError(f"Use {PASSWORD_MIN} to {PASSWORD_MAX} characters.")
    if any(char.isspace() for char in password):
        raise serializers.ValidationError("Spaces and other whitespace are not allowed.")
    try:
        validate_password(password, user)
    except DjangoValidationError as error:
        raise serializers.ValidationError(list(error.messages))


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "role", "is_active", "created_at"]


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(max_length=PASSWORD_MAX, trim_whitespace=False)


class CreateUserSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(trim_whitespace=False)
    role = serializers.ChoiceField(
        choices=ASSIGNABLE_ROLES,
        error_messages={"invalid_choice": "Role must be auditor or technician."},
    )

    def validate_username(self, value):
        if not USERNAME_PATTERN.match(value):
            raise serializers.ValidationError("Use 3-32 letters, numbers, dots, hyphens or underscores.")
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("That username is already taken.")
        return value

    def validate(self, attrs):
        try:
            check_password_policy(attrs["password"], User(username=attrs["username"]))
        except serializers.ValidationError as error:
            raise serializers.ValidationError({"password": error.detail})
        return attrs


class UpdateUserSerializer(serializers.Serializer):
    role = serializers.ChoiceField(
        choices=ASSIGNABLE_ROLES,
        required=False,
        error_messages={"invalid_choice": "Role must be auditor or technician."},
    )
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide a role or is_active.")
        return attrs


class SetPasswordSerializer(serializers.Serializer):
    password = serializers.CharField(trim_whitespace=False)

    def validate_password(self, value):
        check_password_policy(value, self.context["target"])
        return value
