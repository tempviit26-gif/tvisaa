import uuid
from django.db import models
from django.conf import settings


class Order(models.Model):
    """Customer order."""

    STATUS_CHOICES = [
        ('payment_not_received', 'Payment Not Received'),
        ('payment_received', 'Payment Received'),
        ('payment_failed', 'Payment Failed'),
        ('preparing', 'Preparing Your Order'),
        ('packed_shipped', 'Packed and Shipped'),
        ('delivered', 'Delivered'),
        ('cancelled', 'Cancelled'),
        ('refunded', 'Refunded'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='orders')
    address = models.ForeignKey('users.Address', on_delete=models.SET_NULL, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='payment_not_received')
    subtotal_amount = models.DecimalField(max_digits=12, decimal_places=2)
    shipping_charge = models.DecimalField(max_digits=8, decimal_places=2, default=0.00)
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    razorpay_order_id = models.CharField(max_length=255, blank=True, null=True)
    razorpay_payment_id = models.CharField(max_length=255, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'orders'
        verbose_name = 'Order'
        verbose_name_plural = 'Orders'
        ordering = ['-created_at']

    def __str__(self):
        return f'Order #{str(self.id)[:8]} — {self.user.name}'

    def save(self, *args, **kwargs):
        # BUSINESS RULE: Shipping is ALWAYS free
        self.shipping_charge = 0.00
        # Total = subtotal - discount (no shipping)
        self.total_amount = self.subtotal_amount - self.discount_amount
        
        original_order = None
        if self.pk:
            original_order = Order.objects.filter(pk=self.pk).only('status').first()

        is_new = original_order is None
        status_changed = False
        if original_order:
            status_changed = original_order.status != self.status

        super().save(*args, **kwargs)

        if is_new:
            OrderStatusHistory.objects.create(
                order=self,
                status=self.status,
                note='Order created'
            )
        elif status_changed:
            OrderStatusHistory.objects.create(
                order=self,
                status=self.status,
                note=f'Status updated to {self.status}'
            )

    def _notify_user(self):
        """Send dynamic notifications for order status changes (Email + WhatsApp) with verbose logging."""
        from django.core.mail import EmailMultiAlternatives
        from django.conf import settings
        import traceback
        
        subject = f'{settings.STORE_NAME} — Order #{str(self.id)[:8]} Update'
        message = (
            f"Hello {self.user.name},\n\n"
            f"Your order #{str(self.id)[:8]} status is now: {self.status.upper()}.\n\n"
            f"Thank you for shopping with us!\n"
            f"— {settings.STORE_NAME}"
        )
        
        # Email via Brevo REST API
        try:
            print(f"\n[ORDER EMAIL DEBUG] Attempting to email status update to {self.user.email} via Brevo API")
            import requests
            headers = {
                'accept': 'application/json',
                'api-key': settings.ANYMAIL['BREVO_API_KEY'],
                'content-type': 'application/json'
            }
            payload = {
                "sender": {"name": settings.STORE_NAME, "email": settings.DEFAULT_FROM_EMAIL},
                "to": [{"email": self.user.email, "name": self.user.name}],
                "subject": subject,
                "textContent": message,
            }
            response = requests.post('https://api.brevo.com/v3/smtp/email', headers=headers, json=payload)
            
            if response.status_code in [200, 201, 202]:
                print(f"[SUCCESS] Order status email successfully sent to {self.user.email}. MsgId: {response.json().get('messageId')}")
            else:
                print(f"[ERROR] Brevo API rejected the order update email! Status: {response.status_code}")
                print(f"[ERROR] Brevo Response: {response.text}")
        except Exception as e:
            print(f"[ERROR] [ORDER EMAIL ERROR] Failed to request Brevo API for {self.user.email}")
            print(f"[ERROR] [EMAIL EXCEPTION DETAIL]: {type(e).__name__} - {str(e)}")
            traceback.print_exc()

        # WhatsApp via Twilio
        if self.address and self.user.phone:
            try:
                from twilio.rest import Client
                print(f"\n[ORDER TWILIO DEBUG] Attempting to WhatsApp status update to {self.user.phone}")
                client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
                
                to_phone = self.user.phone if self.user.phone.startswith('+') else f"+{self.user.phone}"
                from_phone = settings.TWILIO_WHATSAPP_NUMBER if settings.TWILIO_WHATSAPP_NUMBER.startswith('whatsapp:') else f"whatsapp:{settings.TWILIO_WHATSAPP_NUMBER}"
                print(f"[ORDER TWILIO DEBUG] FROM: {from_phone} | TO: whatsapp:{to_phone}")
                
                wa_message = client.messages.create(
                    body=f"Hi {self.user.name}, your {settings.STORE_NAME} order #{str(self.id)[:8]} is now *{self.status.upper()}*.",
                    from_=from_phone,
                    to=f"whatsapp:{to_phone}"
                )
                print(f"[SUCCESS] Order status WhatsApp successfully sent to {to_phone}. SID: {wa_message.sid}")
            except Exception as e:
                print(f"[ERROR] [ORDER TWILIO ERROR] Failed to WhatsApp order status update to {self.user.phone}")
                print(f"[ERROR] [TWILIO EXCEPTION DETAIL]: {type(e).__name__} - {str(e)}")
                traceback.print_exc()


class OrderItem(models.Model):
    """Line item in an order."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    variant = models.ForeignKey('products.ProductVariant', on_delete=models.SET_NULL, null=True)
    quantity = models.PositiveIntegerField()
    price_at_purchase = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'order_items'
        verbose_name = 'Order Item'
        verbose_name_plural = 'Order Items'

    def __str__(self):
        variant_name = self.variant.product.name if self.variant else 'Deleted Product'
        return f'{variant_name} × {self.quantity}'

    @property
    def line_total(self):
        return self.price_at_purchase * self.quantity


class OrderStatusHistory(models.Model):
    """Audit trail of order status changes."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='status_history')
    status = models.CharField(max_length=20, choices=Order.STATUS_CHOICES)
    note = models.TextField(blank=True, null=True)
    changed_at = models.DateTimeField(auto_now_add=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'order_status_history'
        verbose_name = 'Order Status History'
        verbose_name_plural = 'Order Status History'
        ordering = ['-changed_at']

    def __str__(self):
        return f'Order #{str(self.order.id)[:8]} → {self.status}'


class PaymentHistory(models.Model):
    """Record of every payment attempt."""

    PAYMENT_STATUS_CHOICES = [
        ('initiated', 'Initiated'),
        ('success', 'Success'),
        ('failed', 'Failed'),
        ('refunded', 'Refunded'),
        ('partially_refunded', 'Partially Refunded'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='payments')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='payments')
    razorpay_order_id = models.CharField(max_length=255)
    razorpay_payment_id = models.CharField(max_length=255, blank=True, null=True)
    razorpay_signature = models.CharField(max_length=500, blank=True, null=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default='INR')
    status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default='initiated')
    payment_method = models.CharField(max_length=50, blank=True, null=True)
    failure_reason = models.TextField(blank=True, null=True)
    refund_id = models.CharField(max_length=255, blank=True, null=True)
    refund_amount = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    gateway_response = models.JSONField(blank=True, null=True)
    initiated_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payment_history'
        verbose_name = 'Payment History'
        verbose_name_plural = 'Payment History'
        ordering = ['-initiated_at']

    def __str__(self):
        return f'Payment {self.status} — ₹{self.amount} for Order #{str(self.order.id)[:8]}'
