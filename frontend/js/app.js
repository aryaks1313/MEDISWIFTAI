let medicines = [];
let shops = [];
let cart = [];
let prescriptionId = null;
let coordinates = null;
let searchRequest = 0;

async function initializeDashboard() {
    const config = await apiRequest("/config");
    $("support").textContent = config.support_phone
        ? `Customer care: ${config.support_phone}` : "For order help, call the pharmacy listed on your order.";
    shops = await apiRequest("/shops");
    for (const shop of shops) $("shop-filter").add(new Option(shop.name, shop.id));
    renderShops();
    await loadMedicines();
    renderCart();
}

function renderShops() {
    const container = $("shops-list");
    const selected = $("shop-filter").value;
    container.replaceChildren();
    for (const shop of shops.filter(item => !selected || item.id === Number(selected))) {
        const row = element("div");
        locationDetails(row, shop.name, shop.address, shop.latitude, shop.longitude);
        row.append(element("p", `Pharmacy phone: ${shop.phone}`));
        container.append(row);
    }
}

async function loadMedicines() {
    const request = ++searchRequest;
    const container = $("medicine-list");
    const query = new URLSearchParams({search: $("medicine-search").value.trim()});
    if ($("shop-filter").value) query.set("shop_id", $("shop-filter").value);
    try {
        const results = await apiRequest(`/medicines?${query}`);
        if (request !== searchRequest) return;
        medicines = results;
        container.replaceChildren();
        if (!medicines.length) container.textContent = "No medicines found.";
        for (const medicine of medicines) {
            const card = element("article");
            card.className = "medicine-card";
            card.append(
                element("h3", medicine.name),
                element("p", [medicine.brand_name, medicine.strength, medicine.dosage_form].filter(Boolean).join(" · ")),
                element("p", `${medicine.pharmacy_name} · ₹${medicine.price.toFixed(2)} · ${medicine.stock} in stock`),
                element("p", medicine.requires_prescription ? "Prescription required" : "Available without a prescription")
            );
            action(card, "Add to cart", () => addToCart(medicine)).disabled = medicine.stock <= 0;
            container.append(card);
        }
    } catch (error) {
        if (request === searchRequest) container.textContent = error.message;
    }
}

function addToCart(medicine) {
    if (cart.length && cart[0].shop_id !== medicine.shop_id) {
        setMessage("dashboard-message", "Check out one pharmacy at a time. Clear your cart to switch.", true);
        return;
    }
    const existing = cart.find(item => item.id === medicine.id);
    if (existing && existing.quantity >= medicine.stock) {
        setMessage("dashboard-message", "This quantity exceeds available stock.", true);
        return;
    }
    if (existing) existing.quantity += 1;
    else cart.push({...medicine, quantity: 1});
    setMessage("dashboard-message", `Added ${medicine.name} to your cart.`);
    renderCart();
}

function renderCart() {
    const rows = $("cart-list");
    rows.replaceChildren();
    if (!cart.length) rows.textContent = "Your cart is empty.";
    let total = 0;
    for (const item of cart) {
        total += item.price * item.quantity;
        const row = element("div", `${item.name} · ${item.quantity} × ₹${item.price.toFixed(2)} `);
        row.className = "cart-item";
        action(row, "Remove one", () => {
            item.quantity -= 1;
            if (!item.quantity) cart = cart.filter(entry => entry !== item);
            renderCart();
        });
        rows.append(row);
    }
    $("cart-total").textContent = `Total ₹${total.toFixed(2)}`;
    $("place-order-button").disabled = !cart.length;
}

$("medicine-search").addEventListener("input", loadMedicines);
$("shop-filter").addEventListener("change", () => {
    renderShops();
    loadMedicines();
});

$("use-location").addEventListener("click", () => {
    if (!navigator.geolocation) {
        $("location-message").textContent = "Location is unavailable. Enter your address below.";
        return;
    }
    navigator.geolocation.getCurrentPosition(position => {
        coordinates = {delivery_latitude: position.coords.latitude, delivery_longitude: position.coords.longitude};
        $("location-message").textContent = "Location attached to this order.";
    }, () => {
        $("location-message").textContent = "Location access unavailable. You can use your written address.";
    }, {timeout: 10000});
});

$("place-order-button").addEventListener("click", async () => {
    const button = $("place-order-button");
    if (button.disabled) return;
    button.disabled = true;
    try {
        const order = await apiRequest("/orders", {method: "POST", body: {
            items: cart.map(item => ({medicine_id: item.id, quantity: item.quantity})),
            delivery_address: $("delivery-address").value.trim(),
            payment_method: $("payment-method").value,
            prescription_id: prescriptionId,
            ...coordinates
        }});
        cart = [];
        prescriptionId = null;
        $("prescription-form").reset();
        setMessage("prescription-message", "");
        setMessage("order-message", `Order #${order.id} submitted · ${labelStatus(order.status)}`);
        await Promise.all([loadMedicines(), loadOrders()]);
    } catch (error) {
        setMessage("order-message", error.message, true);
    } finally {
        renderCart();
    }
});

$("prescription-form").addEventListener("submit", async event => {
    event.preventDefault();
    const button = event.currentTarget.querySelector("button");
    const checkout = $("place-order-button");
    button.disabled = true;
    checkout.disabled = true;
    prescriptionId = null;
    try {
        const form = new FormData();
        form.append("file", $("prescription-file").files[0]);
        const prescription = await apiRequest("/prescriptions/upload", {method: "POST", body: form});
        prescriptionId = prescription.id;
        setMessage("prescription-message", "Prescription attached. Submit your cart to send it to the pharmacy.");
        const typed = $("typed-text").value.trim();
        if (typed.length >= 2) {
            const analysis = new FormData();
            analysis.append("extracted_text", typed);
            const result = await apiRequest(`/prescriptions/${prescription.id}/analyze`, {method: "POST", body: analysis});
            const matches = [...new Set(result.matches.map(item => item.name))].join(", ");
            setMessage("prescription-message", matches
                ? `Attached. Catalogue matches for pharmacist verification: ${matches}.`
                : "Attached. No catalogue matches found in the typed names.");
        }
    } catch (error) {
        const prefix = prescriptionId ? "Prescription attached. Catalogue lookup failed. " : "";
        setMessage("prescription-message", prefix + error.message, true);
    } finally {
        button.disabled = false;
        renderCart();
    }
});

$("prescription-file").addEventListener("change", () => {
    prescriptionId = null;
    setMessage("prescription-message", "Attach the selected file before submitting your order.");
});
