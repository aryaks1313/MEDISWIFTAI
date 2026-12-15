const $ = id => document.getElementById(id);
const rolePages = {customer: "customer.html", shop_owner: "shop.html", delivery_person: "delivery.html"};
const role = document.body.dataset.role;
const API_BASE = location.port === "5500" ? "http://127.0.0.1:8000/api" : "/api";
let token = sessionStorage.getItem("mediswift-token");

function setMessage(id, content, error = false) {
    $(id).textContent = content;
    $(id).classList.toggle("error", error);
}

async function apiRequest(path, {method = "GET", body, file = false} = {}) {
    const headers = {};
    if (token) headers.Authorization = `Bearer ${token}`;
    if (body && !(body instanceof FormData)) {
        headers["Content-Type"] = "application/json";
        body = JSON.stringify(body);
    }
    const response = await fetch(API_BASE + path, {method, headers, body});
    if (response.ok && file) return {blob: await response.blob(), type: response.headers.get("content-type")};
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
        const detail = Array.isArray(result.detail) ? result.detail.map(item => item.msg).join(". ") : result.detail;
        const error = new Error(detail || `Request failed (${response.status})`);
        error.status = response.status;
        throw error;
    }
    return result;
}

function element(tag, content) {
    const node = document.createElement(tag);
    if (content !== undefined) node.textContent = content;
    return node;
}

function labelStatus(value) {
    return value ? value.replaceAll("_", " ") : "Unavailable";
}

function action(parent, title, callback) {
    const button = element("button", title);
    button.type = "button";
    button.addEventListener("click", async () => {
        button.disabled = true;
        try {
            await callback();
        } catch (error) {
            setMessage("dashboard-message", error.message, true);
        } finally {
            button.disabled = false;
        }
    });
    parent.append(button);
    return button;
}

function mapLink(address, lat, lon) {
    const query = lat != null && lon != null ? `${lat},${lon}` : address;
    const link = element("a", "Open map");
    link.href = "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent(query);
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    return link;
}

function locationDetails(parent, label, address, lat, lon) {
    if (!address) return;
    const line = element("p", `${label}: ${address} · `);
    line.append(mapLink(address, lat, lon));
    parent.append(line);
}

function mutateOrder(order, route, method = "POST", body) {
    return apiRequest(`/orders/${order.id}/${route}`, {method, body}).then(async () => {
        setMessage("dashboard-message", `Order #${order.id} updated.`);
        await loadOrders();
        if (role === "shop_owner") await loadInventory();
    });
}

function statusButton(container, order, title, status) {
    action(container, title, () => mutateOrder(order, "status", "PATCH", {status}));
}

async function showPrescription(order, parent) {
    const details = await apiRequest(`/prescriptions/${order.prescription_id}`);
    parent.replaceChildren(element("p", details.typed_text || "No typed medicine names supplied."));
    const {blob, type} = await apiRequest(`/prescriptions/${order.prescription_id}/file`, {file: true});
    const link = element("a", "Download the original prescription");
    const extension = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}[type] || "bin";
    link.href = URL.createObjectURL(blob);
    link.download = `prescription-${order.prescription_id}.${extension}`;
    link.addEventListener("click", () => setTimeout(() => {
        URL.revokeObjectURL(link.href);
        link.remove();
    }, 1000), {once: true});
    parent.append(link);
}

function shopOrderActions(parent, order, couriers) {
    if (order.status === "awaiting_prescription_review") {
        const details = element("div");
        const review = element("select");
        review.setAttribute("aria-label", "Prescription review decision");
        for (const [value, title] of Object.entries({
            approved_by_pharmacist: "Approve prescription",
            rejected_by_pharmacist: "Reject prescription",
            needs_clarification: "Request clarification and close the order"
        })) review.add(new Option(title, value));
        const notes = element("textarea");
        notes.placeholder = "Document the review decision";
        notes.setAttribute("aria-label", "Pharmacist review notes");
        notes.maxLength = 1000;
        const saveReview = action(parent, "Save review", () => mutateOrder(order, "review", "POST", {
            status: review.value, pharmacist_notes: notes.value.trim()
        }));
        saveReview.disabled = true;
        action(parent, "Load prescription", async () => {
            await showPrescription(order, details);
            saveReview.disabled = false;
        });
        parent.append(details, review, notes, saveReview);
    }
    if (order.status === "placed") statusButton(parent, order, "Accept order", "confirmed");
    if (["awaiting_prescription_review", "placed", "confirmed"].includes(order.status)) {
        statusButton(parent, order, "Cancel order", "cancelled");
    }
    if (order.status === "confirmed") {
        if (order.payment_status === "submitted") action(parent, "Accept demo payment", () => mutateOrder(order, "settlement"));
        if (order.payment_method === "cash_on_delivery" || order.payment_status === "paid") {
            statusButton(parent, order, "Mark ready for pickup", "ready_for_pickup");
        }
    }
    if (order.status === "ready_for_pickup") {
        const select = element("select");
        select.setAttribute("aria-label", "Delivery person");
        for (const courier of couriers) select.add(new Option(courier.name, courier.id));
        parent.append(select);
        action(parent, "Assign delivery", () => mutateOrder(order, "assign-delivery", "POST", {
            delivery_person_id: Number(select.value)
        })).disabled = !couriers.length;
    }
    if (order.status === "delivered" && order.courier_payout === "pending") {
        action(parent, "Record demo courier payout", () => mutateOrder(order, "settlement"));
    }
}

let orderRequest = 0;
async function loadOrders() {
    const requestNumber = ++orderRequest;
    const container = $("orders-list");
    try {
        const [orders, couriers] = await Promise.all([
            apiRequest("/orders"), role === "shop_owner" ? apiRequest("/delivery-people") : []
        ]);
        if (requestNumber !== orderRequest) return;
        container.replaceChildren();
        if (!orders.length) container.textContent = "No orders yet.";
        for (const order of orders) {
            const row = element("article");
            row.className = "order-item";
            row.append(element("h3", `Order #${order.id} · ${labelStatus(order.status)}`));
            row.append(element("p", `₹${Number(order.total_amount).toFixed(2)} · ${labelStatus(order.payment_method)} · ${labelStatus(order.payment_status)}`));
            if (order.items.length) row.append(element("p", order.items.map(item => `${item.name} × ${item.quantity}`).join(", ")));
            if (order.shop) {
                locationDetails(row, "Pickup at " + order.shop.name, order.shop.address, order.shop.latitude, order.shop.longitude);
                row.append(element("p", `Pharmacy phone: ${order.shop.phone}`));
            }
            locationDetails(row, "Delivery", order.delivery_address, order.delivery_latitude, order.delivery_longitude);
            if (order.delivery_person) row.append(element("p", `Courier: ${order.delivery_person}`));
            if (order.prescription_status) row.append(element("p", `Prescription: ${labelStatus(order.prescription_status)}`));
            if (order.review_notes) row.append(element("p", order.review_notes));
            if (order.courier_payout) row.append(element("p", `Demo courier payout: ${labelStatus(order.courier_payout)}`));
            const controls = element("div");
            controls.className = "actions";
            if (role === "shop_owner") shopOrderActions(controls, order, couriers);
            if (role === "customer" && order.status === "confirmed" && order.payment_method === "demo_online" && order.payment_status === "pending") {
                action(controls, "Submit demo online payment", () => mutateOrder(order, "payment"));
            }
            if (role === "delivery_person") {
                const next = {
                    assigned_to_delivery: ["Accept delivery", "delivery_accepted"],
                    delivery_accepted: ["Confirm pickup", "picked_up"],
                    picked_up: ["Start delivery", "out_for_delivery"],
                    out_for_delivery: [order.payment_method === "cash_on_delivery" ? "Record cash and complete" : "Complete delivery", "delivered"]
                }[order.status];
                if (next) statusButton(controls, order, ...next);
            }
            row.append(controls);
            container.append(row);
        }
    } catch (error) {
        if (requestNumber === orderRequest) container.textContent = error.message;
    }
}

if (role) {
    $("logout-button").addEventListener("click", () => {
        sessionStorage.removeItem("mediswift-token");
        location.replace("index.html");
    });
    $("refresh-orders-button").addEventListener("click", loadOrders);
    window.addEventListener("DOMContentLoaded", async () => {
        try {
            const user = await apiRequest("/auth/me");
            if (user.role !== role) {
                location.replace(rolePages[user.role] || "index.html");
                return;
            }
            $("user-name").textContent = user.name;
            $("dashboard").classList.remove("hidden");
            await Promise.all([loadOrders(), window.initializeDashboard?.()]);
        } catch (error) {
            if (!$("dashboard").classList.contains("hidden")) {
                setMessage("dashboard-message", error.message, true);
            } else {
                sessionStorage.removeItem("mediswift-token");
                location.replace("index.html");
            }
        }
    });
}
