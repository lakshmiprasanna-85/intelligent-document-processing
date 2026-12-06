from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from rest_framework.response import Response
from rest_framework.views import APIView


def home(request):
    return redirect("dashboard")


@login_required
def dashboard(request):
    """One dashboard shell for every role; the content adapts to the role."""
    return render(request, "dashboard.html")


class MeView(APIView):
    """Returns the logged-in user's basic identity and role."""

    def get(self, request):
        user = request.user
        return Response({"username": user.username, "email": user.email, "role": user.role})
