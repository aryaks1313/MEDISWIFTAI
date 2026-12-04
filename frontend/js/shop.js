const shopForm = $("shop-form");
const inventoryForm = $("inventory-form");
let editing = null;

async function initializeDashboard() {
    const shop = await apiRequest("/shop");
    if (shop) {
        for (const field of shopForm.elements) {
            if (field.name) field.value = shop[field.name] ?? "";
        }
    }
    await loadInventory();
}

shopForm.addEventListener("submit", async event => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(shopForm));
    for (const key of ["latitude", "longitude"]) values[key] = values[key] === "" ? null : Number(values[key]);
    try {
        await apiRequest("/shop", {method: "PUT", body: values});
        setMessage("dashboard-message", "Pharmacy profile saved.");
    } catch (error) {
        setMessage("dashboard-message", error.message, true);
    }
});

function resetInventoryForm() {
    editing = null;
    inventoryForm.reset();
    $("save-medicine").textContent = "Add medicine";
}

$("clear-medicine").addEventListener("click", resetInventoryForm);

inventoryForm.addEventListener("submit", async event => {
    event.preventDefault();
    const button = $("save-medicine");
    button.disabled = true;
    const values = Object.fromEntries(new FormData(inventoryForm));
    values.price = Number(values.price);
    values.stock = Number(values.stock);
    values.requires_prescription = inventoryForm.elements.requires_prescription.checked;
    try {
        await apiRequest(editing ? `/medicines/${editing}` : "/medicines", {
            method: editing ? "PUT" : "POST", body: values
        });
        resetInventoryForm();
        setMessage("dashboard-message", "Inventory saved.");
        await loadInventory();
    } catch (error) {
        setMessage("dashboard-message", error.message, true);
    } finally {
        button.disabled = false;
    }
});

async function loadInventory() {
    const medicines = await apiRequest("/shop/medicines");
    const list = $("inventory-list");
    list.replaceChildren();
    if (!medicines.length) list.textContent = "No medicines listed.";
    for (const medicine of medicines) {
        const card = element("article");
        card.className = "medicine-card";
        card.append(
            element("h3", medicine.name),
            element("p", `₹${medicine.price.toFixed(2)} · ${medicine.stock} in stock`),
            element("p", medicine.requires_prescription ? "Prescription required" : "Available without a prescription")
        );
        action(card, "Edit", () => {
            editing = medicine.id;
            for (const field of inventoryForm.elements) {
                if (field.type === "checkbox") field.checked = medicine[field.name];
                else if (field.name) field.value = medicine[field.name] ?? "";
            }
            $("save-medicine").textContent = "Save changes";
            inventoryForm.elements.name.focus();
        });
        action(card, "Remove listing", async () => {
            await apiRequest(`/medicines/${medicine.id}`, {method: "DELETE"});
            if (editing === medicine.id) resetInventoryForm();
            await loadInventory();
        });
        list.append(card);
    }
}
