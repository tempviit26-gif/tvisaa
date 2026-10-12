from django.urls import path
from . import views, admin_views

urlpatterns = [
    path('create/', views.CreateOrderView.as_view(), name='order-create'),
    path('verify-payment/', views.VerifyPaymentView.as_view(), name='order-verify-payment'),
    path('payment-failed/', views.PaymentFailedView.as_view(), name='order-payment-failed'),
    path('webhook/', views.RazorpayWebhookView.as_view(), name='razorpay-webhook'),
    path('', views.OrderListView.as_view(), name='order-list'),
    path('<uuid:pk>/', views.OrderDetailView.as_view(), name='order-detail'),
    path('<uuid:pk>/cancel/', views.OrderCancelView.as_view(), name='order-cancel'),
    path('<uuid:pk>/payments/', views.OrderPaymentsView.as_view(), name='order-payments'),
    path('admin/analytics/', admin_views.AdminDashboardAnalyticsView.as_view(), name='admin-order-analytics'),
    path('admin/', admin_views.AdminOrderListView.as_view(), name='admin-order-list'),
    path('admin/<uuid:pk>/', admin_views.AdminOrderDetailView.as_view(), name='admin-order-detail'),
]
