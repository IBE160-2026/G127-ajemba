from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, HttpResponse, HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.urls import reverse

from core import jobs

from . import notice
from .services import (
    MSG_CHOOSE_FIRST,
    MSG_TOO_BIG,
    QuizRefused,
    RetryRefused,
    UploadRejected,
    acknowledge_notice,
    answer_question,
    attempt_results,
    create_lecture_from_upload,
    get_lecture,
    get_lecture_for_write,
    get_quiz_page,
    get_summary,
    is_example_lecture,
    next_question,
    notice_is_current,
    reap_stale,
    retry_lecture,
    retry_quiz,
    skip_question,
    start_again,
    start_quiz,
    uploads_left_today,
)


def login_required_unless_example(view):
    """Every lecture page needs a login, except those of the Example Lecture (AD-8.5). This only opens
    the door to the view: the view still asks the services, which refuse every write on the example."""
    guarded = login_required(view)

    @wraps(view)
    def wrapper(request, lecture_id):
        if not is_example_lecture(lecture_id):
            return guarded(request, lecture_id)
        response = view(request, lecture_id)
        response["Cache-Control"] = "no-store"  # Back must not show an old state of the demo quiz
        return response

    return wrapper


@login_required_unless_example
def lecture_detail(request, lecture_id):
    """The Processing page while the lecture is processing or failed (AD-11). The Summary page
    replaces the Ready part in story 3.4."""
    reap_stale()
    lecture = get_lecture(request.user, lecture_id)
    if lecture.status == "ready":
        return redirect("lecture_summary", lecture_id=lecture.id)
    return render(request, "lectures/detail.html", {"lecture": lecture, "poll_seconds": settings.POLL_SECONDS})


@login_required_unless_example
def lecture_summary(request, lecture_id):
    """The Summary page (FR-8, FR-9, FR-11). Owner only (or the Example Lecture): a wrong owner and a
    missing id give the same 404. A lecture that is not ready goes to its Processing page. No AI call."""
    reap_stale()
    lecture, parts = get_summary(request.user, lecture_id)
    if lecture.status != "ready":
        return redirect("lecture_detail", lecture_id=lecture.id)
    return render(request, "lectures/summary.html", {"lecture": lecture, "parts": parts})


@login_required_unless_example
def retry(request, lecture_id):
    """Try a failed lecture again, at most 3 times. The owner check comes before the method check."""
    get_lecture_for_write(request.user, lecture_id)
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    try:
        with transaction.atomic():
            retry_lecture(request.user, lecture_id)
            jobs.enqueue(jobs.SUMMARY, lecture_id)
    except RetryRefused as refused:
        lecture = get_lecture(request.user, lecture_id)
        context = {"lecture": lecture, "poll_seconds": settings.POLL_SECONDS, "error": str(refused)}
        return render(request, "lectures/detail.html", context, status=400)
    return redirect("lecture_detail", lecture_id=lecture_id)


@login_required
def upload(request):
    """Upload one PDF. All checks live in the service; a rejection shows its message (AD-20)."""
    error = ""
    if request.method == "POST":
        uploaded = request.FILES.get("pdf")
        if request.POST.get("notice_ack") and not notice_is_current(request.user):
            acknowledge_notice(request.user)  # stored at once, whatever happens to the file
        try:
            if getattr(request, "upload_too_big", False):
                raise UploadRejected(MSG_TOO_BIG)  # the upload handler stopped reading at 10 MB + 1
            lecture = create_lecture_from_upload(request.user, uploaded)
        except UploadRejected as rejected:
            error = str(rejected)
        else:
            jobs.enqueue(jobs.SUMMARY, lecture.id)  # runs after the commit (AD-3.4)
            return redirect("lecture_detail", lecture_id=lecture.id)
        finally:
            # Django's own temporary copy of the upload is removed on every path.
            if uploaded is not None:
                uploaded.close()
    context = {
        "error": error,
        "notice": notice,
        "show_notice": not notice_is_current(request.user),
        "uploads_per_day": settings.UPLOADS_PER_DAY,
        "uploads_left": uploads_left_today(request.user),
    }
    return render(request, "lectures/upload.html", context, status=400 if error else 200)


# --- Multiple choice quiz (story 4.2; wireframe 06) ----------------------------------------------

def _plain_number(value):
    """True only for 1 to 9 ASCII digits. `str.isdigit` also accepts characters such as a superscript two,
    which `int()` cannot read, and a very long digit string cannot be read either."""
    return value.isascii() and value.isdigit() and len(value) <= 9


def _to_results(request, lecture_id):
    url = reverse("lecture_results", args=[lecture_id])
    if request.headers.get("HX-Request"):
        response = HttpResponse(status=200)
        response["HX-Redirect"] = url  # htmx navigates the whole page
        return response
    return redirect(url)


def quiz_response(request, lecture_id, error="", status=200):
    """Render the quiz for its current state: the whole page, or only the panel for an htmx request (AD-22).

    The panel is rebuilt from the database every time, so a reload resumes where the student was (AD-11.2).
    No AI call is made here. Another user's lecture and a missing id give the same bare 404.
    """
    reap_stale()
    show = request.GET.get("q", "")
    page = get_quiz_page(
        request.user, lecture_id, show=int(show) if _plain_number(show) else None, session=request.session
    )
    lecture = page["lecture"]
    if lecture.status != "ready":
        return redirect("lecture_detail", lecture_id=lecture.id)
    if page["state"] == "finished":  # the last question is done: the score lives on the Results page (story 4.3)
        return _to_results(request, lecture.id)
    context = {**page, "error": error, "poll_seconds": settings.POLL_SECONDS, "n_questions": settings.N_MC,
               "retries_left": settings.RETRY_LIMIT - (page["quiz"].retry_count if page["quiz"] else 0)}
    if request.headers.get("HX-Request"):
        # htmx does not swap a 4xx answer, so a refusal inside the panel is sent as 200 (nothing is stored).
        return render(request, "lectures/_quiz_panel.html", context, status=200)
    return render(request, "lectures/quiz.html", context, status=status)


@login_required_unless_example
def quiz_choice(request, lecture_id):
    """The Multiple choice tab. GET is safe: it never starts a job."""
    return quiz_response(request, lecture_id)


def _post_only(request, lecture_id, door=get_lecture_for_write):
    """Owner check first, so a wrong owner gets the 404 whatever the method (AD-8).

    Actions that only save the visitor's own quiz progress pass `door=get_lecture`: on the Example
    Lecture that progress goes to the session, and the example itself is not changed."""
    door(request.user, lecture_id)
    return None if request.method == "POST" else HttpResponseNotAllowed(["POST"])


def _quiz_action(request, lecture_id, action, door=get_lecture_for_write):
    """Run one POST action. A refusal shows its plain message and changes nothing."""
    refused = _post_only(request, lecture_id, door)
    if refused:
        return refused
    try:
        action()
    except QuizRefused as refusal:
        return quiz_response(request, lecture_id, error=str(refusal), status=400)
    if request.headers.get("HX-Request"):
        return quiz_response(request, lecture_id)
    return redirect("quiz_choice", lecture_id=lecture_id)


def _question_id(request):
    value = request.POST.get("question", "")
    if not _plain_number(value):
        raise Http404()
    return int(value)


@login_required_unless_example
def quiz_start(request, lecture_id):
    """First open: `not_made -> making` and one job, queued after the commit (AD-3.4)."""
    def action():
        with transaction.atomic():
            quiz, started = start_quiz(request.user, lecture_id)
            if started:
                jobs.enqueue(jobs.QUIZ, quiz.id)

    return _quiz_action(request, lecture_id, action)


@login_required_unless_example
def quiz_retry(request, lecture_id):
    def action():
        with transaction.atomic():
            quiz = retry_quiz(request.user, lecture_id)
            jobs.enqueue(jobs.QUIZ, quiz.id)

    return _quiz_action(request, lecture_id, action)


@login_required_unless_example
def quiz_answer(request, lecture_id):
    def action():
        question_id = _question_id(request)
        choice = request.POST.get("choice")
        if not choice:
            raise QuizRefused(MSG_CHOOSE_FIRST)
        answer_question(request.user, lecture_id, question_id, choice, session=request.session)

    return _quiz_action(request, lecture_id, action, door=get_lecture)


@login_required_unless_example
def quiz_skip(request, lecture_id):
    def action():
        skip_question(request.user, lecture_id, _question_id(request), session=request.session)

    return _quiz_action(request, lecture_id, action, door=get_lecture)


@login_required_unless_example
def quiz_next(request, lecture_id):
    def action():
        next_question(request.user, lecture_id, _question_id(request), session=request.session)

    return _quiz_action(request, lecture_id, action, door=get_lecture)


# --- Results (story 4.3; wireframe 09) -----------------------------------------------------------

@login_required_unless_example
def lecture_results(request, lecture_id):
    """The Results tab. GET is safe and makes no AI call. Another user's lecture and a missing id give the
    same bare 404; a lecture that is not ready goes to its Processing page."""
    reap_stale()
    page = attempt_results(request.user, lecture_id, session=request.session)
    if page["lecture"].status != "ready":
        return redirect("lecture_detail", lecture_id=page["lecture"].id)
    return render(request, "lectures/results.html", page)


@login_required_unless_example
def results_again(request, lecture_id):
    """Start again: the stored questions, a new attempt, no AI call (FR-12). POST only; owner check first."""
    refused = _post_only(request, lecture_id, door=get_lecture)
    if refused:
        return refused
    try:
        start_again(request.user, lecture_id, session=request.session)
    except QuizRefused as refusal:
        page = attempt_results(request.user, lecture_id, session=request.session)
        return render(request, "lectures/results.html", {**page, "error": str(refusal)}, status=400)
    return redirect("quiz_choice", lecture_id=lecture_id)
