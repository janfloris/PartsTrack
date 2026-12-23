document.addEventListener("DOMContentLoaded", () => {
    const modalElement = document.getElementById("appDialog");
    const modal = bootstrap.Modal.getOrCreateInstance(modalElement);
    const titleElement = document.getElementById("appDialogTitle");
    const messageElement = document.getElementById("appDialogMessage");
    const cancelButton = document.getElementById("appDialogCancel");
    const confirmButton = document.getElementById("appDialogConfirm");
    let resolveDialog = null;
    let dialogConfirmed = false;
    let dialogQueue = Promise.resolve();

    function finishDialog(confirmed) {
        if (!resolveDialog) return;

        dialogConfirmed = confirmed;
        modal.hide();
    }

    modalElement.addEventListener("hidden.bs.modal", () => {
        if (!resolveDialog) return;

        const resolve = resolveDialog;
        resolveDialog = null;
        resolve(dialogConfirmed);
        dialogConfirmed = false;
    });

    confirmButton.addEventListener("click", () => {
        finishDialog(true);
    });

    function showDialog({
        message,
        title,
        confirmLabel,
        variant,
        cancelable
    }) {
        const result = dialogQueue.then(() => new Promise(resolve => {
            resolveDialog = resolve;
            titleElement.textContent = title;
            messageElement.textContent = message;
            confirmButton.textContent = confirmLabel;
            confirmButton.className = "btn btn-" + variant;
            cancelButton.classList.toggle("d-none", !cancelable);
            modal.show();
        }));

        dialogQueue = result.then(() => undefined);
        return result;
    }

    window.showConfirmationDialog = (message, options = {}) => showDialog({
        message,
        title: options.title || "Please confirm",
        confirmLabel: options.confirmLabel || "Continue",
        variant: options.variant || "primary",
        cancelable: true
    });

    window.showAlertDialog = (message, options = {}) => showDialog({
        message,
        title: options.title || "Notice",
        confirmLabel: options.confirmLabel || "OK",
        variant: options.variant || "primary",
        cancelable: false
    });

    document.addEventListener("submit", async event => {
        const form = event.target;

        if (!(form instanceof HTMLFormElement) ||
            !form.hasAttribute("data-confirm")) {
            return;
        }

        if (form.dataset.dialogConfirmed === "true") {
            delete form.dataset.dialogConfirmed;
            return;
        }

        event.preventDefault();
        const submitter = event.submitter;

        if (form.dataset.dialogPending === "true") return;
        form.dataset.dialogPending = "true";

        try {
            const confirmed = await window.showConfirmationDialog(
                form.dataset.confirm,
                {
                    title: form.dataset.confirmTitle,
                    confirmLabel: form.dataset.confirmLabel,
                    variant: form.dataset.confirmVariant
                }
            );

            if (!confirmed || !form.isConnected) return;

            form.dataset.dialogConfirmed = "true";

            if (submitter && form.contains(submitter)) {
                form.requestSubmit(submitter);
            } else {
                form.requestSubmit();
            }
        } finally {
            delete form.dataset.dialogPending;
        }
    });
});
