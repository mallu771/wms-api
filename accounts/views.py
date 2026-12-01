import hashlib

from django.conf import settings
from django.contrib.auth import authenticate
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .authentication import issue_token
from .models import AuthToken, Role, User
from .permissions import IsAdmin
from .serializers import (
    CreateUserSerializer,
    LoginSerializer,
    SetPasswordSerializer,
    UpdateUserSerializer,
    UserSerializer,
)


def error_response(code: str, detail: str, http_status: int) -> Response:
    return Response({"code": code, "detail": detail}, status=http_status)


def _throttle_key(request, username: str) -> str:
    raw = f"{request.META.get('REMOTE_ADDR', '')}|{username.lower()}"
    return "login-fail:" + hashlib.sha256(raw.encode()).hexdigest()


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get_authenticate_header(self, request):
        return "Token"

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = _throttle_key(request, data["username"])
        if cache.get(key, 0) >= settings.LOGIN_MAX_FAILURES:
            return error_response(
                "too_many_attempts",
                "Too many failed sign-in attempts. Wait a few minutes and try again.",
                status.HTTP_429_TOO_MANY_REQUESTS,
            )
        user = authenticate(request, username=data["username"], password=data["password"])
        if user is None:
            cache.add(key, 0, settings.LOGIN_LOCKOUT_SECONDS)
            cache.incr(key)
            # Same message for unknown user, wrong password and removed access.
            return error_response(
                "invalid_credentials", "Incorrect username or password.", status.HTTP_401_UNAUTHORIZED
            )
        cache.delete(key)
        raw, token = issue_token(user)
        return Response({"token": raw, "expires_at": token.expires_at, "user": UserSerializer(user).data})


class LogoutView(APIView):
    def post(self, request):
        request.auth.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    def get(self, request):
        return Response(UserSerializer(request.user).data)


class UserListView(APIView):
    permission_classes = [IsAdmin]

    def get(self, request):
        return Response(UserSerializer(User.objects.all(), many=True).data)

    def post(self, request):
        serializer = CreateUserSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                user = User.objects.create_user(**serializer.validated_data)
        except IntegrityError:
            return error_response("username_taken", "That username is already taken.", status.HTTP_409_CONFLICT)
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class UserDetailView(APIView):
    """Change a role, remove access or restore it. Users are never hard deleted."""

    permission_classes = [IsAdmin]

    @transaction.atomic
    def patch(self, request, user_id):
        user = get_object_or_404(User.objects.select_for_update(), pk=user_id)
        if user.role == Role.ADMIN:
            return error_response(
                "admin_protected",
                "Admin accounts cannot be re-assigned or removed here.",
                status.HTTP_403_FORBIDDEN,
            )
        serializer = UpdateUserSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        for field, value in serializer.validated_data.items():
            setattr(user, field, value)
        user.save(update_fields=list(serializer.validated_data))
        if not user.is_active:
            AuthToken.objects.filter(user=user).delete()
        return Response(UserSerializer(user).data)


class SetPasswordView(APIView):
    permission_classes = [IsAdmin]

    @transaction.atomic
    def post(self, request, user_id):
        user = get_object_or_404(User.objects.select_for_update(), pk=user_id)
        if user.role == Role.ADMIN and user.pk != request.user.pk:
            return error_response(
                "admin_protected",
                "You can only change your own admin password.",
                status.HTTP_403_FORBIDDEN,
            )
        serializer = SetPasswordSerializer(data=request.data, context={"target": user})
        serializer.is_valid(raise_exception=True)
        user.set_password(serializer.validated_data["password"])
        user.save(update_fields=["password"])
        # Every existing session of that account ends, including the caller's own on self-reset.
        AuthToken.objects.filter(user=user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
