from rest_framework.permissions import BasePermission

from .models import Role


def role_required(*roles: str):
    """Permission class allowing authenticated users that hold one of `roles`."""

    class HasRole(BasePermission):
        message = "Your role does not allow this action."

        def has_permission(self, request, view):
            user = request.user
            return bool(user and user.is_authenticated and user.role in roles)

    return HasRole


IsAdmin = role_required(Role.ADMIN)
CanViewDashboard = role_required(Role.ADMIN, Role.AUDITOR)
CanMoveStock = role_required(Role.ADMIN, Role.TECHNICIAN)
