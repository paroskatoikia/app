from rest_framework.permissions import BasePermission

TECHNICIAN_GROUP = 'Technician'


def is_technician(user):
    return bool(user.is_authenticated and user.groups.filter(name=TECHNICIAN_GROUP).exists())


class BusinessAccess(BasePermission):
    """Existing authenticated users, excluding restricted technicians."""
    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and not is_technician(request.user))


class TechnicianReadAccess(BasePermission):
    """Allow technicians to read explicitly approved operational endpoints."""
    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and (
            not is_technician(request.user) or request.method in ('GET', 'HEAD', 'OPTIONS')
        ))


class TechnicianEntryAccess(BasePermission):
    """Allow technicians to read and submit, but not edit or delete."""
    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and (
            not is_technician(request.user) or request.method in ('GET', 'HEAD', 'OPTIONS', 'POST')
        ))
