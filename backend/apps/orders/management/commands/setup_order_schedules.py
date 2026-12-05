from django.core.management.base import BaseCommand
from django_q.models import Schedule


class Command(BaseCommand):
    help = 'Create or update Django-Q2 schedules for order maintenance tasks.'

    def handle(self, *args, **options):
        schedule, created = Schedule.objects.update_or_create(
            name='release_expired_pending_orders',
            defaults={
                'func': 'apps.orders.tasks.release_expired_pending_orders',
                'schedule_type': Schedule.MINUTES,
                'minutes': 5,
                'repeats': -1,
            },
        )
        action = 'Created' if created else 'Updated'
        self.stdout.write(
            self.style.SUCCESS(
                f'{action} schedule "{schedule.name}" ({schedule.func}) every {schedule.minutes} minutes.'
            )
        )
