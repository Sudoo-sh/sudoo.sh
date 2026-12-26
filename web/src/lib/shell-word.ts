// A name in a command to copy: a branch may hold characters a shell reads as more than text ("fix(#12)", "a;b").

/** `value` as one word of a POSIX shell: as it is when it is plain, else in single quotes. */
export const shellWord = (value: string): string =>
  /^[\w@%+=:,./-]+$/.test(value) ? value : `'${value.replaceAll("'", `'\\''`)}'`;
