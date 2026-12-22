import { useEffect, useState } from "react";

/** `value` once it has not changed for `delay` milliseconds (what is being typed). */
export function useDebounced<T>(value: T, delay = 450): T {
  const [shown, setShown] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setShown(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return shown;
}
