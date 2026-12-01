"use strict";

const tabs = [...document.querySelectorAll('[role="tab"]')];
function selectTab(tab) {
  for (const item of tabs) {
    const selected = item === tab;
    item.setAttribute("aria-selected", String(selected));
    item.tabIndex = selected ? 0 : -1;
    document.getElementById(item.getAttribute("aria-controls")).hidden = !selected;
  }
}
for (const tab of tabs) {
  tab.addEventListener("click", () => selectTab(tab));
  tab.addEventListener("keydown", event => {
    const index = tabs.indexOf(tab);
    let target;
    if (event.key === "ArrowRight") target = tabs[(index + 1) % tabs.length];
    if (event.key === "ArrowLeft") target = tabs[(index + tabs.length - 1) % tabs.length];
    if (event.key === "Home") target = tabs[0];
    if (event.key === "End") target = tabs.at(-1);
    if (target) { event.preventDefault(); selectTab(target); target.focus(); }
  });
}

const labels = {relevance:"Relevance", specificity:"Specificity", logic:"Logic", reasoning:"Reasoning"};
const answer = document.getElementById("answer");
document.getElementById("question").textContent = sample.question;
const dimensions = sample.review.answer_reviews[0].dimensions;
const buttons = dimensions.map((dimension, index) => {
  const button = document.createElement("button");
  button.textContent = labels[dimension.dimension];
  button.setAttribute("aria-pressed", String(index === 0));
  button.addEventListener("click", () => showEvidence(index));
  document.getElementById("dimensions").append(button);
  return button;
});
function showEvidence(index) {
  const dimension = dimensions[index];
  for (const [i, button] of buttons.entries()) button.setAttribute("aria-pressed", String(i === index));
  answer.replaceChildren();
  const quote = dimension.evidence_quote;
  const start = quote ? sample.answer.indexOf(quote) : -1;
  if (start >= 0) {
    const mark = document.createElement("mark");
    mark.textContent = quote;
    answer.append(document.createTextNode(sample.answer.slice(0, start)), mark,
      document.createTextNode(sample.answer.slice(start + quote.length)));
  } else answer.textContent = sample.answer;
  document.getElementById("score").textContent = dimension.score === null ? "Unassessed" : `${dimension.score} / 5`;
  document.getElementById("dimension-title").textContent = labels[dimension.dimension];
  document.getElementById("explanation").textContent = dimension.explanation;
  document.getElementById("suggestion").textContent = dimension.suggestion;
}
showEvidence(0);
