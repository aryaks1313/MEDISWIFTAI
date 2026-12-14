const demoPassword = "MediSwiftDemo2026!";

async function signIn(email, password) {
    try {
        const result = await apiRequest("/auth/login", {method: "POST", body: {email, password}});
        sessionStorage.setItem("mediswift-token", result.access_token);
        location.replace(rolePages[result.user.role]);
    } catch (error) {
        setMessage("auth-message", error.message, true);
    }
}

$("login-form").addEventListener("submit", event => {
    event.preventDefault();
    signIn($("login-email").value.trim(), $("login-password").value);
});

function toggleRegistration(show) {
    $("login-form").classList.toggle("hidden", show);
    $("show-register-button").classList.toggle("hidden", show);
    $("register-form").classList.toggle("hidden", !show);
}

$("show-register-button").addEventListener("click", () => toggleRegistration(true));
$("show-login-button").addEventListener("click", () => toggleRegistration(false));
$("register-form").addEventListener("submit", async event => {
    event.preventDefault();
    try {
        const email = $("register-email").value.trim();
        await apiRequest("/auth/register", {method: "POST", body: {
            name: $("register-name").value.trim(),
            email,
            password: $("register-password").value,
            role: $("register-role").value
        }});
        $("register-form").reset();
        $("login-email").value = email;
        toggleRegistration(false);
        setMessage("auth-message", "Account created. Sign in to continue.");
    } catch (error) {
        setMessage("auth-message", error.message, true);
    }
});

apiRequest("/config").then(config => {
    const roleLabels = {
        customer: "Customer",
        shop_owner: "Pharmacy owner",
        delivery_person: "Delivery partner"
    };
    const roles = config.registration_roles || ["customer"];
    $("register-role").replaceChildren(...roles.map(role => new Option(roleLabels[role], role)));
    $("register-role-field").classList.toggle("hidden", roles.length < 2);
    if (!config.demo) return;
    $("demo-accounts").classList.remove("hidden");
    for (const button of document.querySelectorAll("[data-demo]")) {
        button.addEventListener("click", () => signIn(`${button.dataset.demo}@mediswift.demo`, demoPassword));
    }
}).catch(error => setMessage("auth-message", error.message, true));
