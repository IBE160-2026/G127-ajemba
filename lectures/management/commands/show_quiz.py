from django.core.management.base import BaseCommand, CommandError

from lectures.models import Question, Quiz
from lectures.services import is_right_option


class Command(BaseCommand):
    help = "Print the stored multiple choice questions of a lecture with options and the correct one, for a human check. No AI call."

    def add_arguments(self, parser):
        parser.add_argument("lecture_id", type=int)

    def handle(self, *args, **options):
        quiz = Quiz.objects.filter(lecture_id=options["lecture_id"], type=Quiz.MC).first()
        if quiz is None:
            raise CommandError("This lecture has no quiz.")
        if quiz.status != Quiz.READY:
            raise CommandError(f"The quiz is {quiz.status}, not ready.")
        self.stdout.write(f"Made with: {quiz.generated_with}")
        for question in Question.objects.filter(quiz=quiz).select_related("summary_part"):
            self.stdout.write(f"\nQuestion {question.order} (part {question.summary_part.order}: {question.summary_part.heading}; slides {question.source_refs})")
            self.stdout.write(question.text)
            for option in question.options:
                mark = "  <== correct" if is_right_option(question, option["key"]) else ""
                self.stdout.write(f"  {option['key']}. {option['text']}{mark}")
