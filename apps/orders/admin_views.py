from django.db.models import Sum, Count, Q
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from django.shortcuts import get_object_or_404
from datetime import timedelta

from .models import Order, OrderItem
from .serializers import OrderDetailSerializer, OrderListSerializer
from apps.products.models import Product, ProductVariant


class IsAdminOrStaff(permissions.BasePermission):
    """Ensure the user is authenticated and is staff or superuser."""
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser))


class AdminOrderListView(APIView):
    """GET /api/orders/admin/ — List all store orders with filters."""
    permission_classes = [IsAdminOrStaff]

    def get(self, request):
        status_param = request.query_params.get('status')
        search_param = request.query_params.get('search')

        qs = Order.objects.select_related('user', 'address').prefetch_related('items__variant__product').order_by('-created_at')

        if status_param and status_param != 'All':
            qs = qs.filter(status=status_param)

        if search_param:
            qs = qs.filter(
                Q(id__icontains=search_param) |
                Q(user__name__icontains=search_param) |
                Q(user__email__icontains=search_param) |
                Q(address__city__icontains=search_param)
            )

        orders_data = []
        for o in qs:
            orders_data.append({
                'id': str(o.id),
                'short_id': str(o.id)[:8].upper(),
                'customer': o.user.name or o.user.email,
                'email': o.user.email,
                'phone': o.user.phone or (o.address.phone if o.address else ''),
                'items': o.items.count(),
                'total': float(o.total_amount),
                'subtotal': float(o.subtotal_amount),
                'shipping': float(o.shipping_charge),
                'status': o.status,
                'status_display': o.get_status_display(),
                'date': o.created_at.strftime('%b %d, %Y'),
                'created_at': o.created_at.isoformat(),
                'city': o.address.city if o.address else 'N/A',
                'state': o.address.state if o.address else 'N/A',
                'tracking_link': o.tracking_link or '',
            })

        return Response({
            'success': True,
            'data': orders_data,
            'message': 'Orders retrieved'
        })


class AdminOrderDetailView(APIView):
    """
    GET /api/orders/admin/<uuid:pk>/ — Retrieve full order detail
    PATCH /api/orders/admin/<uuid:pk>/ — Update order status or tracking link
    """
    permission_classes = [IsAdminOrStaff]

    def get(self, request, pk):
        order = get_object_or_404(Order.objects.select_related('user', 'address').prefetch_related('items__variant__product', 'status_history'), pk=pk)
        return Response({
            'success': True,
            'data': OrderDetailSerializer(order).data,
            'message': 'Order detail retrieved'
        })

    def patch(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        new_status = request.data.get('status')
        tracking_link = request.data.get('tracking_link')

        valid_statuses = [choice[0] for choice in Order.STATUS_CHOICES]
        if new_status:
            if new_status not in valid_statuses:
                return Response({'success': False, 'error': f'Invalid status. Allowed: {valid_statuses}'}, status=status.HTTP_400_BAD_REQUEST)
            order.status = new_status

        if tracking_link is not None:
            order.tracking_link = tracking_link

        order.save()
        return Response({
            'success': True,
            'data': OrderDetailSerializer(order).data,
            'message': f'Order {order.id} updated successfully'
        })


class AdminDashboardAnalyticsView(APIView):
    """GET /api/orders/admin/analytics/ — Aggregated KPI metrics and trends for operations."""
    permission_classes = [IsAdminOrStaff]

    def get(self, request):
        now = timezone.now()
        thirty_days_ago = now - timedelta(days=30)

        all_orders = Order.objects.all()
        recent_orders = all_orders.filter(created_at__gte=thirty_days_ago)

        # Totals
        total_revenue = all_orders.filter(
            status__in=['payment_received', 'preparing', 'packed_shipped', 'delivered']
        ).aggregate(total=Sum('total_amount'))['total'] or 0

        recent_revenue = recent_orders.filter(
            status__in=['payment_received', 'preparing', 'packed_shipped', 'delivered']
        ).aggregate(total=Sum('total_amount'))['total'] or 0

        total_orders_count = all_orders.count()
        recent_orders_count = recent_orders.count()

        # Low stock products (total stock < 5)
        low_stock_products = []
        for p in Product.objects.filter(is_active=True).prefetch_related('variants'):
            stk = p.total_stock
            if stk < 5:
                low_stock_products.append({
                    'id': str(p.id),
                    'name': p.name,
                    'stock': stk,
                })

        # Order status distribution
        status_counts = dict(all_orders.values_list('status').annotate(count=Count('status')))
        status_breakdown = [
            {'name': 'Delivered', 'value': status_counts.get('delivered', 0), 'status_key': 'delivered'},
            {'name': 'Shipped', 'value': status_counts.get('packed_shipped', 0), 'status_key': 'packed_shipped'},
            {'name': 'Preparing', 'value': status_counts.get('preparing', 0), 'status_key': 'preparing'},
            {'name': 'Payment Recv', 'value': status_counts.get('payment_received', 0), 'status_key': 'payment_received'},
            {'name': 'Pending', 'value': status_counts.get('payment_not_received', 0), 'status_key': 'payment_not_received'},
            {'name': 'Cancelled', 'value': status_counts.get('cancelled', 0), 'status_key': 'cancelled'},
        ]

        # 7-day revenue trend
        seven_days_trend = []
        for i in range(6, -1, -1):
            day = now - timedelta(days=i)
            day_start = day.replace(hour=0, minute=0, second=0, microsecond=0)
            day_end = day.replace(hour=23, minute=59, second=59, microsecond=999999)
            day_orders = all_orders.filter(created_at__gte=day_start, created_at__lte=day_end)
            day_rev = day_orders.filter(
                status__in=['payment_received', 'preparing', 'packed_shipped', 'delivered']
            ).aggregate(total=Sum('total_amount'))['total'] or 0
            seven_days_trend.append({
                'period': day.strftime('%a'),
                'revenue': float(day_rev),
                'orders': day_orders.count(),
            })

        return Response({
            'success': True,
            'data': {
                'total_revenue': float(total_revenue),
                'recent_revenue': float(recent_revenue),
                'total_orders': total_orders_count,
                'recent_orders': recent_orders_count,
                'low_stock_count': len(low_stock_products),
                'low_stock_items': low_stock_products[:10],
                'status_distribution': status_breakdown,
                'trends': {
                    '7D': seven_days_trend,
                }
            },
            'message': 'Analytics retrieved'
        })
