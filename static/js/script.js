"use strict";

document.addEventListener("DOMContentLoaded", function () {

    // 1. Complaint description character counter
    const description = document.getElementById("description");
    const characterCount = document.getElementById("characterCount");

    if (description && characterCount) {
        function updateCharacterCount() {
            characterCount.textContent = description.value.length;
        }

        description.addEventListener("input", updateCharacterCount);
        updateCharacterCount();
    }

    // 2. Signup password confirmation
    const signupForm = document.getElementById("signupForm");

    if (signupForm) {
        signupForm.addEventListener("submit", function (event) {
            const password = document.getElementById("password");
            const confirmPassword =
                document.getElementById("confirm_password");

            if (
                password &&
                confirmPassword &&
                password.value !== confirmPassword.value
            ) {
                event.preventDefault();
                alert("Passwords do not match. Please try again.");
                confirmPassword.focus();
            }
        });
    }

    // 3. Basic complaint form validation
    const complaintForm = document.getElementById("complaintForm");

    if (complaintForm) {
        complaintForm.addEventListener("submit", function (event) {
            const title = document.getElementById("title");
            const complaintDescription =
                document.getElementById("description");

            if (title && !title.value.trim()) {
                event.preventDefault();
                alert("Please enter a complaint title.");
                title.focus();
                return;
            }

            if (
                complaintDescription &&
                complaintDescription.value.trim().length < 10
            ) {
                event.preventDefault();
                alert("Please describe your complaint in at least 10 characters.");
                complaintDescription.focus();
            }
        });
    }

    // 4. Sidebar toggle for smaller screens
    const sidebarToggle = document.getElementById("sidebarToggle");
    const sidebar = document.querySelector(".sidebar");

    if (sidebarToggle && sidebar) {
        sidebarToggle.addEventListener("click", function () {
            sidebar.classList.toggle("sidebar-open");
        });
    }

    // 5. Confirmation before logout
    const logoutLinks = document.querySelectorAll(".logout-link");

    logoutLinks.forEach(function (link) {
        link.addEventListener("click", function (event) {
            const confirmed = window.confirm(
                "Are you sure you want to log out?"
            );

            if (!confirmed) {
                event.preventDefault();
            }
        });
    });

});
