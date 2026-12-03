// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import Quiz from "./Quiz";
import { quizzes } from "./knowledge-data";

afterEach(cleanup);

describe("Check My Understanding", () => {
  it("lists every learning track and starts with the first", () => {
    render(<Quiz />);
    for (const track of Object.keys(quizzes)) {
      expect(screen.getByRole("button", { name: track })).toBeTruthy();
    }
    expect(screen.getAllByText(/QUESTION \d\d/)).toHaveLength(7);
  });

  it("requires every answer, then scores and explains", () => {
    render(<Quiz />);
    const questions = quizzes["Spans and Trace Shape"];
    const submit = screen.getByRole("button", { name: /Check all 7 answers/ });
    expect((submit as HTMLButtonElement).disabled).toBe(true);
    const groups = document.querySelectorAll(".question .answers");
    groups.forEach((group, index) => {
      const choice = index === 0 ? questions[index].correct : 0;
      fireEvent.click(group.querySelectorAll("button")[choice]);
    });
    expect((submit as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(submit);
    expect(screen.getByRole("status").textContent).toContain(`1 / 7 correct`);
    expect(screen.getAllByText(questions[0].explanation).length).toBeGreaterThan(0);
  });

  it("resets when the track changes and when try again is pressed", () => {
    render(<Quiz />);
    document.querySelectorAll(".question .answers").forEach((group) => fireEvent.click(group.querySelector("button") as HTMLButtonElement));
    fireEvent.click(screen.getByRole("button", { name: /Check all 7 answers/ }));
    fireEvent.click(screen.getByRole("button", { name: /Try again/ }));
    expect(screen.getByRole("button", { name: /Check all 7 answers/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "GenAI Semantic Conventions" }));
    expect(screen.getByRole("heading", { level: 3, name: quizzes["GenAI Semantic Conventions"][0].prompt })).toBeTruthy();
  });
});
