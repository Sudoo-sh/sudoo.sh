import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { DockerNetworking, ServerCheck } from "@/api/types";
import { Callout } from "@/components/app/basics";
import { useT } from "@/i18n";
import words from "@/i18n/setup";
import { DOCKER_DEFAULTS_COMMAND } from "@/lib/docker-defaults";

export function DockerNetworkingNotice({ networking }: { networking?: DockerNetworking }) {
  const t = useT(words).server.dockerNetworking;
  const pools = networking?.address_pools;
  const restoreOff = networking?.live_restore === false;
  if (pools !== "built_in" && pools !== "not_reported" && !restoreOff) return null;
  return (
    <Callout tone={pools === "built_in" || restoreOff ? "warning" : "info"}>
      <div className="stack-sm">
        <strong>{t.title}</strong>
        {pools === "built_in" && <p>{t.builtIn}</p>}
        {pools === "not_reported" && <p>{t.notReported}</p>}
        {restoreOff && <p>{t.liveRestoreOff}</p>}
        <p>
          {t.fixBefore} <code dir="ltr">{DOCKER_DEFAULTS_COMMAND}</code> {t.fixAfter}
        </p>
      </div>
    </Callout>
  );
}

/** Settings only mounts this for admins. The server check is read-only and enforces its own auth. */
export function DockerNetworkingCheck() {
  const { data } = useQuery({
    queryKey: ["docker-networking-check"],
    queryFn: () => api.get<ServerCheck>("/setup/server-check"),
    retry: false,
  });
  return data?.engine.current === "docker" ? <DockerNetworkingNotice networking={data.docker_networking} /> : null;
}
