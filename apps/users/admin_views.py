from rest_framework import permissions, status
from rest_framework.views import APIView
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.db.models import Q
from .models import User, Address
from .serializers import UserProfileSerializer


class IsAdminOrStaff(permissions.BasePermission):
    """Ensure user is staff or superuser."""
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser))


class AdminUserListView(APIView):
    """
    GET /api/users/admin/ — List users with search and filtering
    POST /api/users/admin/ — Create a new staff/customer user
    """
    permission_classes = [IsAdminOrStaff]

    def get(self, request):
        search = request.query_params.get('search')
        role = request.query_params.get('role')  # staff, customer, all
        status_filter = request.query_params.get('status')  # active, inactive, all

        qs = User.objects.prefetch_related('addresses').order_by('-created_at')

        if search:
            qs = qs.filter(
                Q(name__icontains=search) |
                Q(email__icontains=search) |
                Q(phone__icontains=search)
            )

        if role == 'staff':
            qs = qs.filter(Q(is_staff=True) | Q(is_superuser=True))
        elif role == 'customer':
            qs = qs.filter(is_staff=False, is_superuser=False)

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

        is_staff = str(data.get('is_staff', 'false')).lower() in ('true', '1')
        is_superuser = str(data.get('is_superuser', 'false')).lower() in ('true', '1')
        is_active = str(data.get('is_active', 'true')).lower() in ('true', '1')
        is_email_verified = str(data.get('is_email_verified', 'true')).lower() in ('true', '1')

        user = User.objects.create_user(
            email=email,
            name=name,
            password=password,
            phone=data.get('phone', ''),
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
                'is_active': user.is_active,
                'is_staff': user.is_staff,
            }
        }, status=status.HTTP_201_CREATED)


class AdminUserDetailView(APIView):
    """
    GET /api/users/admin/<uuid:pk>/ — User detail and address list
    PATCH /api/users/admin/<uuid:pk>/ — Update user details or toggle active/staff status
    DELETE /api/users/admin/<uuid:pk>/ — Delete user
    """
    permission_classes = [IsAdminOrStaff]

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

        if 'name' in data:
            user.name = data['name']
        if 'phone' in data:
            user.phone = data['phone']
        if 'is_active' in data:
            user.is_active = str(data['is_active']).lower() in ('true', '1')
        if 'is_staff' in data:
            user.is_staff = str(data['is_staff']).lower() in ('true', '1')
        if 'is_superuser' in data and request.user.is_superuser:
            user.is_superuser = str(data['is_superuser']).lower() in ('true', '1')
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
