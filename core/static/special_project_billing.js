
document.addEventListener("DOMContentLoaded", function () {
    const method = document.getElementById("id_billing_method");
    if (!method) return;

    function update(clear) {
        for (const [name, active] of [
            ["offer_amount", method.value === "fixed"],
            ["hourly_charge", method.value === "actual"]
        ]) {
            const input = document.getElementById("id_" + name);
            if (!input) continue;

            const row = input.closest(".form-row");
            if (row) row.hidden = !active;

            input.disabled = !active;
            input.required = active;

            if (clear && !active) input.value = "";
        }
    }

    method.addEventListener("change", function () {
        update(true);
    });

    update(false);
});
