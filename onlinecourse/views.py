from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from .models import Choice, Course, Enrollment, Submission


@require_GET
def course_details(request, course_id):
    course = get_object_or_404(
        Course.objects.prefetch_related("lesson_set", "question_set__choice_set"),
        pk=course_id,
    )
    return render(
        request, "onlinecourse/course_details_bootstrap.html", {"course": course}
    )


def extract_answers(request):
    """Read checkbox/radio inputs named choice_<question id>."""
    selected_ids = set()
    for field_name in request.POST:
        if field_name.startswith("choice_"):
            for value in request.POST.getlist(field_name):
                choice_id = int(value)
                if choice_id <= 0:
                    raise ValueError("Choice IDs must be positive integers.")
                selected_ids.add(choice_id)
    return selected_ids


@login_required
@require_POST
def submit(request, course_id):
    course = get_object_or_404(Course, pk=course_id)
    try:
        selected_ids = extract_answers(request)
    except (TypeError, ValueError):
        return HttpResponseBadRequest("Invalid choice IDs.")

    with transaction.atomic():
        selected_choices = list(
            Choice.objects.filter(pk__in=selected_ids, question__course=course)
        )
        if {choice.pk for choice in selected_choices} != selected_ids:
            return HttpResponseBadRequest("A selected choice does not belong to this course.")
        enrollment, _ = Enrollment.objects.get_or_create(
            user=request.user, course=course
        )
        submission = Submission.objects.create(enrollment=enrollment)
        submission.choices.set(selected_choices)

    return redirect(
        "onlinecourse:show_exam_result",
        course_id=course.pk,
        submission_id=submission.pk,
    )


@login_required
@require_GET
def show_exam_result(request, course_id, submission_id):
    course = get_object_or_404(Course, pk=course_id)
    submission = get_object_or_404(
        Submission.objects.select_related("enrollment").prefetch_related("choices"),
        pk=submission_id,
        enrollment__course=course,
        enrollment__user=request.user,
    )
    selected_ids = list(submission.choices.values_list("pk", flat=True))
    selected_id_set = set(selected_ids)
    questions = list(course.question_set.prefetch_related("choice_set").all())
    total_possible = sum(question.grade for question in questions)
    total_score = 0
    question_results = []

    for question in questions:
        choices = list(question.choice_set.all())
        question_selected_ids = selected_id_set.intersection(
            choice.pk for choice in choices
        )
        is_correct = question.is_get_score(question_selected_ids)
        earned = question.grade if is_correct else 0
        total_score += earned
        question_results.append({
            "question": question,
            "choices": choices,
            "selected_ids": sorted(question_selected_ids),
            "is_correct": is_correct,
            "earned": earned,
        })

    grade = (100.0 * total_score / total_possible) if total_possible else 0.0
    passed = bool(total_possible) and grade >= 80
    context = {
        "course": course,
        "submission": submission,
        "selected_ids": selected_ids,
        "grade": grade,
        "total_score": total_score,
        "total_possible": total_possible,
        "question_results": question_results,
        "passed": passed,
        "message": "Congratulations! You passed the exam." if passed else "Please try again.",
    }
    return render(request, "onlinecourse/exam_result_bootstrap.html", context)