"""What the Kubernetes engine needs to know about an application (Framework.cluster_layout).

On Docker the engine makes the containers from the framework's service set (engines/compose.py). Here the framework
gives the objects itself, made with the helpers of manifests.py: an image's user, probes, secrets and volumes differ too
much from the Docker ones, and only one framework runs here. Every pod must satisfy the namespace's Pod Security level
"restricted", which the cluster enforces whatever a framework gives.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, ClassVar


@dataclass(frozen=True, slots=True)
class Workload:
    """The object that keeps the pods of one service. Its container has the service's name."""

    kind: str  # "Deployment" or "StatefulSet"
    object_name: str
    title: str  # as people read it: "the database"
    shown_as: str  # in the server map


class ClusterLayout(ABC):
    workloads: ClassVar[Mapping[str, Workload]]  # service: its workload; the first is the one visitors reach
    host_key: ClassVar[str]  # the .env key that keeps the cluster address of the main service, for the gateway
    code_mount: ClassVar[str] = ""  # where a runner copies the instance's code to; "": there is none to copy
    program: ClassVar[str] = ""  # the command that runs on that code and the settings: one-off runs get both first

    @property
    def main(self) -> str:
        return next(iter(self.workloads))

    def refusal(self, env: Mapping[str, str]) -> str | None:
        """Why this instance cannot run on Kubernetes, or None."""
        return None

    def run_settings(self, name: str) -> list[dict[str, Any]]:
        """The objects with the instance's settings that a one-off run of `program` reads."""
        return []

    @abstractmethod
    def objects(
        self, name: str, env: Mapping[str, str], settings: Any, replicas: Mapping[str, int], nodes: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Every object of the instance in the order they are applied, its namespace and the panel's rights in it
        first. `replicas`: what runs now, for each service."""

    @abstractmethod
    def runner(self, name: str, job_name: str, settings: Any) -> dict[str, Any]:
        """The Job whose pod sleeps beside the instance with its volumes, so one-off commands run in it. Its container
        is called as the main service."""

    def pip_runner(self, name: str, job_name: str, settings: Any) -> dict[str, Any]:
        """Like `runner`, for an application that supports "python_requirements": the pod that installs libraries. Its
        role is "pip", the one manifests.pip_policy says the way out of, and it holds only the folder they go to."""
        raise NotImplementedError("this application has no Python libraries of its own")
