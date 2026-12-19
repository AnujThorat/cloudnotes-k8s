const EMAIL_REGEX = /^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$/;

function showAlert(message, type = "error") {
  const alertEl = document.querySelector("#auth-alert");
  if (!alertEl) return;
  alertEl.textContent = message;
  alertEl.className = `alert alert-${type}`;
  alertEl.hidden = false;
}

function hideAlert() {
  const alertEl = document.querySelector("#auth-alert");
  if (!alertEl) return;
  alertEl.hidden = true;
  alertEl.textContent = "";
}

function extractErrorMessage(data, fallback) {
  if (!data) return fallback;
  if (typeof data.detail === "string") {
    return data.detail;
  }
  if (Array.isArray(data.detail) && data.detail.length > 0) {
    const raw = data.detail[0].msg || fallback;
    return raw.replace(/^Value error,\s*/i, "");
  }
  return fallback;
}

function setupPasswordToggles() {
  document.querySelectorAll(".toggle-password").forEach((button) => {
    button.addEventListener("click", () => {
      const targetId = button.dataset.target;
      const input = document.getElementById(targetId);
      if (!input) return;
      const isHidden = input.type === "password";
      input.type = isHidden ? "text" : "password";
      button.textContent = isHidden ? "Hide" : "Show";
      button.setAttribute("aria-label", isHidden ? "Hide password" : "Show password");
    });
  });
}

function setupLoginForm() {
  const form = document.querySelector("#login-form");
  if (!form) return;

  const params = new URLSearchParams(window.location.search);
  if (params.get("logout") === "1") {
    showAlert("You have been signed out safely.", "success");
  } else if (params.get("session") === "expired") {
    showAlert("Your session expired. Please sign in again.", "error");
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    hideAlert();

    const email = document.querySelector("#email").value.trim().toLowerCase();
    const password = document.querySelector("#password").value;
    const rememberMe = document.querySelector("#remember-me").checked;
    const submitBtn = document.querySelector("#submit-btn");

    if (!EMAIL_REGEX.test(email)) {
      showAlert("Please enter a valid email address.");
      document.querySelector("#email").focus();
      return;
    }
    if (!password) {
      showAlert("Please enter your password.");
      document.querySelector("#password").focus();
      return;
    }

    submitBtn.disabled = true;
    submitBtn.textContent = "Signing in...";

    try {
      const response = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password, remember_me: rememberMe }),
      });
      const data = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(extractErrorMessage(data, "Unable to sign in. Please try again."));
      }
      window.location.replace("/");
    } catch (error) {
      showAlert(error.message);
      submitBtn.disabled = false;
      submitBtn.textContent = "Sign in";
    }
  });
}

function evaluatePasswordRules(password) {
  return {
    length: password.length >= 8 && password.length <= 128,
    upper: /[A-Z]/.test(password),
    lower: /[a-z]/.test(password),
    number: /\d/.test(password),
  };
}

function setupRegisterForm() {
  const form = document.querySelector("#register-form");
  if (!form) return;

  const passwordInput = document.querySelector("#password");
  const confirmInput = document.querySelector("#confirm-password");
  const rulesList = document.querySelector("#pw-rules");
  const matchHint = document.querySelector("#match-hint");

  function updatePasswordHints() {
    const checks = evaluatePasswordRules(passwordInput.value);
    rulesList.querySelectorAll("li").forEach((item) => {
      const passed = checks[item.dataset.rule];
      item.classList.toggle("passed", passed);
    });

    if (!confirmInput.value) {
      matchHint.hidden = true;
      return;
    }
    const matches = passwordInput.value === confirmInput.value;
    matchHint.hidden = false;
    matchHint.textContent = matches ? "Passwords match" : "Passwords do not match";
    matchHint.className = matches ? "field-hint ok" : "field-hint err";
  }

  passwordInput.addEventListener("input", updatePasswordHints);
  confirmInput.addEventListener("input", updatePasswordHints);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    hideAlert();

    const fullName = document.querySelector("#full-name").value.trim().replace(/\s+/g, " ");
    const email = document.querySelector("#email").value.trim().toLowerCase();
    const password = passwordInput.value;
    const confirmPassword = confirmInput.value;
    const submitBtn = document.querySelector("#submit-btn");

    if (fullName.length < 2) {
      showAlert("Full name must be at least 2 characters long.");
      document.querySelector("#full-name").focus();
      return;
    }
    if (!EMAIL_REGEX.test(email)) {
      showAlert("Please enter a valid email address.");
      document.querySelector("#email").focus();
      return;
    }

    const checks = evaluatePasswordRules(password);
    if (!checks.length) {
      showAlert("Password must be at least 8 characters long.");
      passwordInput.focus();
      return;
    }
    if (!checks.upper) {
      showAlert("Password must include at least one uppercase letter.");
      passwordInput.focus();
      return;
    }
    if (!checks.lower) {
      showAlert("Password must include at least one lowercase letter.");
      passwordInput.focus();
      return;
    }
    if (!checks.number) {
      showAlert("Password must include at least one number.");
      passwordInput.focus();
      return;
    }
    if (password !== confirmPassword) {
      showAlert("Passwords do not match.");
      confirmInput.focus();
      return;
    }

    submitBtn.disabled = true;
    submitBtn.textContent = "Creating account...";

    try {
      const response = await fetch("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          full_name: fullName,
          email,
          password,
          confirm_password: confirmPassword,
        }),
      });
      const data = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(extractErrorMessage(data, "Could not create your account."));
      }
      window.location.replace("/");
    } catch (error) {
      showAlert(error.message);
      submitBtn.disabled = false;
      submitBtn.textContent = "Create account";
    }
  });
}

setupPasswordToggles();
setupLoginForm();
setupRegisterForm();
