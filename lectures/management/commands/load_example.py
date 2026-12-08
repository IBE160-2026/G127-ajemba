from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from lectures.example import ExampleDataError, load_example


class Command(BaseCommand):
    help = "Load the Example Lecture for Demo Mode from example_lecture.json (AD-10.1). Safe to repeat."

    def handle(self, *args, **options):
        try:
            result = load_example(Path(settings.EXAMPLE_LECTURE_FILE))
        except ExampleDataError as error:
            raise CommandError(str(error)) from None
        self.stdout.write(f"Example lecture: {result}")
