from rest_framework import permissions, status
from rest_framework.views import APIView
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.db.models import Q
from .models import User, Address


class IsAdminOrStaff(permissions.BasePermission):
    """Ensure user is staff or superuser."""
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and (
                request.user.is_staff or request.user.is_superuser or request.user.role in ('super_admin', 'admin', 'manager')
            )
        )


class IsSuperAdminOrAdmin(permissions.BasePermission):
    """Restricted to Super Admin or Admin only (managers excluded)."""
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and (
                request.user.is_superuser or request.user.role in ('super_admin', 'admin')
            )
        )


class AdminUserListView(APIView):
    """
    GET /api/users/admin/ — List users with search and filtering
    POST /api/users/admin/ — Create a new staff/customer user (Super Admin or Admin only)
    """
    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsSuperAdminOrAdmin()]
        return [IsAdminOrStaff()]

    def get(self, request):
        search = request.query_params.get('search')
        role_filter = request.query_params.get('role')  # super_admin, admin, manager, customer, all
        status_filter = request.query_params.get('status')  # active, inactive, all

        qs = User.objects.prefetch_related('addresses').order_by('-created_at')

        if search:
            qs = qs.filter(
                Q(name__icontains=search) |
                Q(email__icontains=search) |
                Q(phone__icontains=search)
            )

        if role_filter and role_filter != 'all':
            qs = qs.filter(role=role_filter)

        if status_filter == 'active':
            qs = qs.filter(is_active=True)
        elif status_filter == 'inactive':
            qs = qs.filter(is_active=False)

        users_data = []
        for u in qs:
            users_data.append({
                'id': str(u.id),
                'name': u.name,
                'email': u.email,
                'phone': u.phone,
                'role': u.role,
                'role_display': u.get_role_display(),
                'is_active': u.is_active,
                'is_staff': u.is_staff,
                'is_superuser': u.is_superuser,
                'is_email_verified': u.is_email_verified,
                'created_at': u.created_at.strftime('%Y-%m-%d %H:%M'),
                'address_count': u.addresses.count(),
            })

        return Response({'success': True, 'data': users_data})

    def post(self, request):
        data = request.data
        email = data.get('email')
        name = data.get('name')
        password = data.get('password')
        role = data.get('role', User.ROLE_CUSTOMER)

        if not email or not name or not password:
            return Response(
                {'error': 'Email, Name, and Password are required.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if User.objects.filter(email=email).exists():
            return Response(
                {'error': 'A user with this email already exists.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Managers, Admins, and Super Admins get is_staff=True so they can log into the operational dashboard
        is_staff = role in (User.ROLE_SUPER_ADMIN, User.ROLE_ADMIN, User.ROLE_MANAGER)
        is_superuser = role == User.ROLE_SUPER_ADMIN

        # Only super admins can create another super admin
        if role == User.ROLE_SUPER_ADMIN and not request.user.is_superuser and request.user.role != User.ROLE_SUPER_ADMIN:
            return Response(
                {'error': 'Only Super Admins can create another Super Admin account.'},
                status=status.HTTP_403_FORBIDDEN
            )

        is_active = str(data.get('is_active', 'true')).lower() in ('true', '1')
        is_email_verified = str(data.get('is_email_verified', 'true')).lower() in ('true', '1')

        user = User.objects.create_user(
            email=email,
            name=name,
            password=password,
            phone=data.get('phone', ''),
            role=role,
            is_active=is_active,
            is_staff=is_staff,
            is_superuser=is_superuser,
            is_email_verified=is_email_verified,
        )

        return Response({
            'success': True,
            'message': 'User created successfully.',
            'data': {
                'id': str(user.id),
                'name': user.name,
                'email': user.email,
                'role': user.role,
                'role_display': user.get_role_display(),
                'is_active': user.is_active,
                'is_staff': user.is_staff,
            }
        }, status=status.HTTP_201_CREATED)


class AdminUserDetailView(APIView):
    """
    GET /api/users/admin/<uuid:pk>/ — User detail and address list
    PATCH /api/users/admin/<uuid:pk>/ — Update user details or toggle active/staff/role status
    DELETE /api/users/admin/<uuid:pk>/ — Delete user (Super Admin & Admin only)
    """
    def get_permissions(self):
        if self.request.method == 'DELETE':
            return [IsSuperAdminOrAdmin()]
        return [IsAdminOrStaff()]

    def get(self, request, pk):
        user = get_object_or_404(User, pk=pk)
        addresses = [{
            'id': str(a.id),
            'full_name': a.full_name,
            'street': a.street,
            'city': a.city,
            'state': a.state,
            'pincode': a.pincode,
            'is_default': a.is_default
        } for a in user.addresses.all()]

        return Response({
            'success': True,
            'data': {
                'id': str(user.id),
                'name': user.name,
                'email': user.email,
                'phone': user.phone,
                'role': user.role,
                'role_display': user.get_role_display(),
                'is_active': user.is_active,
                'is_staff': user.is_staff,
                'is_superuser': user.is_superuser,
                'is_email_verified': user.is_email_verified,
                'created_at': user.created_at.strftime('%Y-%m-%d %H:%M'),
                'addresses': addresses,
            }
        })

    def patch(self, request, pk):
        user = get_object_or_404(User, pk=pk)
        data = request.data

        # If user is a manager, they cannot edit other staff/admin accounts
        is_manager = request.user.role == User.ROLE_MANAGER
        if is_manager and user.role in (User.ROLE_SUPER_ADMIN, User.ROLE_ADMIN, User.ROLE_MANAGER) and str(user.id) != str(request.user.id):
            return Response(
                {'error': 'Managers cannot modify other staff or administrator accounts.'},
                status=status.HTTP_403_FORBIDDEN
            )

        if 'name' in data:
            user.name = data['name']
        if 'phone' in data:
            user.phone = data['phone']
        if 'is_active' in data:
            user.is_active = str(data['is_active']).lower() in ('true', '1')

        if 'role' in data:
            new_role = data['role']
            if new_role == User.ROLE_SUPER_ADMIN and not request.user.is_superuser and request.user.role != User.ROLE_SUPER_ADMIN:
                return Response({'error': 'Only Super Admins can promote an account to Super Admin.'}, status=status.HTTP_403_FORBIDDEN)
            user.role = new_role
            user.is_staff = new_role in (User.ROLE_SUPER_ADMIN, User.ROLE_ADMIN, User.ROLE_MANAGER)
            user.is_superuser = new_role == User.ROLE_SUPER_ADMIN

        if 'is_email_verified' in data:
            user.is_email_verified = str(data['is_email_verified']).lower() in ('true', '1')
        if 'password' in data and data['password']:
            user.set_password(data['password'])

        user.save()

        return Response({
            'success': True,
            'message': 'User updated successfully.',
            'data': {
                'id': str(user.id),
                'name': user.name,
                'email': user.email,
                'phone': user.phone,
                'role': user.role,
                'role_display': user.get_role_display(),
                'is_active': user.is_active,
                'is_staff': user.is_staff,
                'is_superuser': user.is_superuser,
            }
        })

    def delete(self, request, pk):
        if str(request.user.id) == str(pk):
            return Response({'error': 'You cannot delete your own account.'}, status=status.HTTP_400_BAD_REQUEST)

        user = get_object_or_404(User, pk=pk)
        user.delete()
        return Response({'success': True, 'message': 'User deleted successfully.'})
