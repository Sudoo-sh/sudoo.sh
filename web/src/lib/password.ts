// The password rules, the same as the server's (accounts.password_problem, NIST SP 800-63B): length over forced
// character classes, and no passwords that are guessed first. The server checks again and decides; this only answers
// sooner, so it must never call a rule met that the server would refuse. Both sides are held to the limits and lists in
// password-rules.json and to the passwords in password-rules.examples.json (tests/test_password_rules.py).

import rules from "./password-rules.json";

/** What the server can refuse a password for, in the order it looks. */
export type PasswordProblem = "length" | "control" | "personal" | "common" | "sequence" | "repeat" | "different";

export interface Person {
  /** the user name, when the account has one; without it, the one the panel will make from the address */
  username?: string;
  email?: string;
  names?: string[];
}

/** The user name the panel makes from an e-mail address (accounts.username_for), before a number for a taken one. */
export function usernameFor(email: string): string {
  let local = localPart(email)
    .toLowerCase()
    .replace(/[^a-z0-9._-]/g, "")
    .replace(/^[._-]+|[._-]+$/g, "");
  if (!/^[a-z]/.test(local)) local = local ? `user-${local}` : "user";
  return (local + "xx").slice(0, Math.max(3, local.length)).slice(0, 28);
}

const localPart = (email: string) => email.trim().split("@")[0]!;

/** Every run of characters in a row, both ways, that counts as a sequence. */
const SEQUENCES = rules.sequences.flatMap((sequence) =>
  [sequence, [...sequence].reverse().join("")].flatMap((text) =>
    Array.from({ length: text.length - rules.sequence_length + 1 }, (_, i) => text.slice(i, i + rules.sequence_length)),
  ),
);

/** The same character more times in a row than allowed (as in Python, "." is anything but a new line). */
const REPEAT = new RegExp(`([^\\n])\\1{${rules.max_repeat}}`, "u");

function personalParts({ username, email = "", names = [] }: Person): string[] {
  const local = localPart(email);
  return [username ?? (local && usernameFor(email)), local, ...names.map((name) => name.trim())]
    .filter((part) => [...part].length >= rules.personal_min_length)
    .map((part) => part.toLowerCase());
}

/** Everything the server would refuse this password for. Characters count as the server counts them (an emoji is one). */
export function passwordProblems(password: string, person: Person = {}): PasswordProblem[] {
  const characters = [...password];
  const lowered = password.toLowerCase();
  const broken: Record<PasswordProblem, boolean> = {
    length: characters.length < rules.min_length || characters.length > rules.max_length,
    control: characters.some((c) => c < " " || c === "\x7f"),
    personal: personalParts(person).some((part) => lowered.includes(part)),
    common: rules.common_words.some((word) => lowered.includes(word)),
    sequence: SEQUENCES.some((sequence) => lowered.includes(sequence)),
    repeat: REPEAT.test(password),
    different: new Set(characters).size < rules.min_different,
  };
  return (Object.keys(broken) as PasswordProblem[]).filter((problem) => broken[problem]);
}

/** Whether the rules accept the password. */
export const passwordAccepted = (password: string, person: Person = {}) =>
  passwordProblems(password, person).length === 0;

/** The lines of the list under a new password, in the order they are shown. */
export const PASSWORD_LINES = ["length", "different", "guessable", "repeat", "personal"] as const;
export type PasswordLine = (typeof PASSWORD_LINES)[number];

/** The problems each line speaks for. A tab or another control character has no line of its own: it goes with the length. */
const LINE_PROBLEMS: Record<PasswordLine, readonly PasswordProblem[]> = {
  length: ["length", "control"],
  different: ["different"],
  guessable: ["common", "sequence"],
  repeat: ["repeat"],
  personal: ["personal"],
};

/** The lines a password does not meet. */
export function unmetLines(password: string, person: Person = {}): PasswordLine[] {
  const problems = passwordProblems(password, person);
  return PASSWORD_LINES.filter((line) => LINE_PROBLEMS[line].some((problem) => problems.includes(problem)));
}

/** 0 (not accepted) to 4 (very strong), from the length and the kinds of characters. */
export function strength(password: string, person: Person = {}): 0 | 1 | 2 | 3 | 4 {
  if (!passwordAccepted(password, person)) return 0;
  const kinds = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((re) => re.test(password)).length;
  const points = (password.length >= 16 ? 1 : 0) + (password.length >= 20 ? 1 : 0) + (kinds >= 3 ? 1 : 0);
  return Math.min(4, 1 + points) as 1 | 2 | 3 | 4;
}

/** A random password of 20 characters from an alphabet without look-alikes (0/O, 1/l/I), always a very strong one. */
export function generatePassword(): string {
  const alphabet = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789-_.!";
  for (;;) {
    const bytes = crypto.getRandomValues(new Uint8Array(20));
    const made = Array.from(bytes, (b) => alphabet[b % alphabet.length]).join("");
    if (strength(made) === 4) return made; // about one in 80 has letters only, which is graded lower
  }
}
