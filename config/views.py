from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from lectures.models import Lecture
from lectures.services import attach_latest_results, get_example_lecture, get_lecture, reap_stale
from lectures.views import login_required_unless_example


def home(request):
    return render(request, "home.html")


def demo(request):
    """"Try the demo" (FR-23): open the Example Lecture's Summary, with no account and no key. GET only
    reads. Without a loaded example it says how to load it."""
    lecture = get_example_lecture()
    if lecture is None:
        return render(request, "demo_missing.html")
    return redirect("lecture_summary", lecture_id=lecture.id)


@login_required
def lectures(request):
    """My lectures. Only the user's own lectures, through the owner-scoped manager (AD-8.1)."""
    reap_stale()
    rows = attach_latest_results(request.user, Lecture.objects.for_user(request.user).order_by("-id"))
    context = {"lectures": rows, "poll_seconds": settings.POLL_SECONDS}
    return render(request, "lectures.html", context)


@login_required_unless_example
def lecture_status(request, lecture_id):
    """The one status address, /status/lecture/<id>/ (AD-11.1). htmx polls it; a normal visit
    gets the whole page. `?row=1` is the short form used inside the list."""
    reap_stale()
    lecture = get_lecture(request.user, lecture_id)  # wrong owner and missing id: the same 404
    attach_latest_results(request.user, [lecture])
    context = {"lecture": lecture, "poll_seconds": settings.POLL_SECONDS}
    if request.headers.get("HX-Request"):
        template = "lectures/_status_row.html" if request.GET.get("row") else "lectures/_status.html"
        return render(request, template, context)
    return render(request, "lectures/detail.html", context)


@login_required_unless_example
def quiz_status(request, lecture_id):
    """The quiz status address, /status/quiz/<lecture id>/ (AD-11.1). htmx polls it while the questions are
    made; it returns the panel for the current state, so Ready shows the first question. Safe to repeat."""
    from lectures.views import quiz_response

    return quiz_response(request, lecture_id)
