const medicineChatForm = $("medicine-chat-form");
const medicineChatStatus = $("medicine-chat-status");

medicineChatForm.addEventListener("submit", async event => {
    event.preventDefault();
    const input = $("medicine-chat-question");
    const button = medicineChatForm.querySelector("button");
    const question = input.value.trim();
    if (question.length < 2) return;
    button.disabled = true;
    medicineChatStatus.textContent = "Searching product labels…";

    try {
        const {matches, source} = await apiRequest("/medicine-chat", {
            method: "POST",
            body: {question}
        });
        const reply = element("article");
        reply.append(element("h3", question));
        if (matches.length === 0) {
            reply.append(element("p",
                "I couldn't find a matching labeled use in this library. For advice about what to take, ask a pharmacist."));
        } else {
            const list = element("ul");
            for (const match of matches) {
                const entry = element("li");
                const link = element("a", `US label for ${match.name}`);
                link.href = match.source_url;
                link.target = "_blank";
                link.rel = "noopener noreferrer";
                entry.append(element("strong", match.display_name || match.active_ingredient), element("p", match.uses), link);
                list.append(entry);
            }
            reply.append(
                list,
                element("small", source === "ollama" ? "Ranked by local Ollama" : "Matched by label search")
            );
        }
        const replies = $("medicine-chat-replies");
        replies.prepend(reply);
        if (replies.childElementCount > 10) replies.lastElementChild.remove();
        input.value = "";
        medicineChatStatus.textContent = matches.length ? "Label search complete." : "No matching label found.";
    } catch (error) {
        medicineChatStatus.textContent = error.message;
    } finally {
        button.disabled = false;
    }
});
