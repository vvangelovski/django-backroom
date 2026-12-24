// Moving pictures can be stopped, and don't start for people who asked for less motion.
for (const picture of document.querySelectorAll(".moving-picture")) {
  const holder = picture.parentElement;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "motion-button";
  const show = (isStill) => {
    holder.classList.toggle("is-still", isStill);
    button.textContent = isStill ? "Play" : "Stop";
  };
  button.addEventListener("click", () => show(!holder.classList.contains("is-still")));
  show(matchMedia("(prefers-reduced-motion: reduce)").matches);
  holder.classList.add("has-button");
  holder.append(button);
}
