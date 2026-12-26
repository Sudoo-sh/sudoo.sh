// @vitest-environment jsdom
import { QueryClient } from "@tanstack/react-query";
import { beforeEach, expect, it } from "vitest";
import { keys } from "@/api/queries";
import type { Session } from "@/api/types";
import { endSession, startSession } from "./session-cache";

const person = (user: string) => ({ user }) as unknown as Session;
let client: QueryClient;
beforeEach(() => {
  client = new QueryClient();
});

it("keeps nothing of a session that ended", () => {
  startSession(client, person("maya"));
  client.setQueryData(["instances"], ["shop"]);
  endSession(client);
  expect(client.getQueryData(["instances"])).toBeUndefined();
  expect(client.getQueryData(keys.session)).toBeNull();
});

it("keeps nothing of the session before when another begins", () => {
  startSession(client, person("maya"));
  client.setQueryData(["instances"], ["shop"]);
  startSession(client, person("sam"));
  expect(client.getQueryData(["instances"])).toBeUndefined();
  expect(client.getQueryData(keys.session)).toEqual(person("sam"));
});

it("keeps what the sign-in page shows when a password is wrong", () => {
  client.setQueryData(keys.session, null);
  client.setQueryData(["setup"], { needed: false });
  endSession(client);
  expect(client.getQueryData(["setup"])).toEqual({ needed: false });
});
