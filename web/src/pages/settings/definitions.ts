// The Settings page's definitions (pages/Settings.tsx): its tabs, the groups of settings in each, and which settings
// a tab shows. Their words are in i18n/settings.ts.

import { RESOURCE_KNOBS, type Stage } from "@/api/types";
import words from "@/i18n/settings";

/** `test`: the group has a "Send a test alert" button, by e-mail or to that webhook. */
export type GroupId = Exclude<keyof (typeof words)["en"]["groups"], never>;
export type Group = { id: GroupId | `webhook${1 | 2 | 3}`; keys: string[]; test?: "email" | 1 | 2 | 3 };
export type TabId =
  | "plan"
  | "support"
  | "clients"
  | "maintenance"
  | "sales"
  | "general"
  | "instances"
  | "resources"
  | "odoo"
  | "backups"
  | "security"
  | "domains"
  | "email"
  | "servers"
  | "alerts"
  | "github"
  | "marketplace"
  | "advanced"
  | "about";

/** What new instances can be made with: the last one that is on cannot be turned off (src/sudoo/config.py). */
const OFFERS = ["odoo_enabled", "frappe_enabled"];
export const isLastOffer = (key: string, on: (key: string) => boolean) =>
  OFFERS.includes(key) && on(key) && !OFFERS.some((other) => other !== key && on(other));

export const webhookGroup = (n: 1 | 2 | 3): Group => ({
  id: `webhook${n}`,
  keys: [`alert_webhook_${n}_url`, `alert_webhook_${n}_format`, `alert_webhook_${n}_secret`],
  test: n,
});

/** The tabs of the page and the groups of settings in each (their words are in i18n/settings.ts). Every setting that
 *  can be changed is in one group only; one the page does not know yet shows under Advanced, Other. */
export const TABS: { id: TabId; groups: Group[] }[] = [
  {
    id: "general",
    groups: [
      {
        id: "contact",
        keys: [
          "admin_contact_name",
          "admin_contact_email",
          "admin_contact_phone",
          "brand_color",
          "default_language",
          "tours_enabled",
          "panel_text_selection",
          "panel_context_menu",
          "panel_effects",
          "account_pictures",
          "account_picture_max_kb",
          "account_picture_min_px",
          "account_picture_max_px",
          "overview_recent_activity",
          "show_resource_figures",
          "project_pins",
          "project_pins_max",
          "project_tags_max",
          "project_card_people",
          "project_health_dot",
          "project_quick_actions",
        ],
      },
      {
        id: "interface",
        keys: [
          "ui_customisation",
          "ui_customisation_roles",
          "ui_customisation_max_kb",
          "ui_customisation_versions",
          "ui_customisation_name_max",
          "ui_customisation_import_confirm",
        ],
      },
      {
        id: "visualEffects",
        keys: [
          "visual_effects",
          "visual_effects_default",
          "visual_effects_strength",
          "visual_effects_max_particles",
          "visual_effects_frame_ms",
          "visual_effects_min_fps",
          "visual_effects_max_density",
          "visual_effects_max_images",
          "visual_effects_max_image_kb",
          "visual_effects_max_image_px",
          "visual_effects_play",
          "visual_effects_max_snow",
          "visual_effects_max_balls",
          "visual_effects_max_grains",
        ],
      },
      {
        id: "colourPlugins",
        keys: ["colour_plugins", "colour_plugins_default", "colour_plugins_dark", "colour_plugins_light"],
      },
      { id: "help", keys: ["support_url", "hub_support_url", "docs_url", "plan_pricing_url", "plan_account_url"] },
      { id: "supportBundle", keys: ["support_contact", "support_bundle_email", "support_bundle_log_lines"] },
    ],
  },
  {
    id: "instances",
    groups: [
      {
        id: "newInstances",
        keys: [
          "auto_pause",
          "idle_hours",
          "forgotten_pause_minutes",
          "auto_update",
          "auto_upgrade",
          "delete_after_days",
          "odoo_admin_password",
        ],
      },
      {
        id: "stages",
        keys: [
          "max_production_instances",
          "production_auto_update",
          "staging_delete_after_days",
          "staging_mask_personal_data",
          "staging_mask_rules_max",
        ],
      },
      { id: "confirmations", keys: ["confirm_by_typing", "confirm_by_typing_actions", "confirm_production_restart"] },
      {
        id: "expiry",
        keys: [
          "expiry_warning_days",
          "expiry_grace_days",
          "expiry_extend_max_days",
          "expiry_extend_max_count",
          "expiry_extend_presets",
          "deleted_history_days",
          "expiry_card_days",
          "expiry_card_rows",
          "instance_owner_change",
        ],
      },
      {
        id: "deploys",
        keys: [
          "build_preflight",
          "build_preflight_pinned",
          "build_preflight_timeout_seconds",
          "create_access_check",
          "create_access_check_cache_seconds",
          "create_repository_check",
          "create_repository_check_seconds",
          "errors_technical_details",
          "git_max_parallel",
          "build_failed_modules_status",
          "failure_log_lines",
          "install_python_requirements",
          "install_python_requirements_timeout_seconds",
          "install_python_requirements_max_mb",
          "requirements_pinned_only",
          "requirements_require_hashes",
          "requirements_allow",
          "requirements_deny",
          "requirements_protect_system",
          "kubernetes_requirements_internet",
          "kubernetes_requirements_ports",
          "kubernetes_requirements_addresses",
          "cutover_checklist",
          "cutover_checklist_steps",
          "cutover_checklist_valid_hours",
          "engine_move_no_answer",
        ],
      },
      {
        id: "projects",
        keys: [
          "project_production_branches",
          "project_auto_development",
          "project_max_auto_development",
          "project_new_branch_version",
          "project_version_from_branch_name",
          "project_new_branch_commit_tries",
          "project_new_branch_commit_wait_seconds",
          "project_development_demo_data",
          "project_staging_on_push",
          "project_odoo_auto_update",
          "project_update_mode",
          "project_upgrade_mode",
          "project_long_upgrade_action",
          "project_when_full",
          "project_branch_deleted",
          "project_upgrade_test_on_push",
          "project_builds_kept",
          "project_development_on_new_commit",
          "project_module_install",
          "project_modules",
          "project_submodule_modules",
          "project_submodule_paths",
          "project_test_suite",
          "project_test_tags",
          "project_staging_tests",
          "project_test_timeout_minutes",
          "project_commit_statuses",
          "build_fix_suggestions",
          "build_fix_pull_requests",
          "project_email_pusher",
          "project_promotion_backup_hours",
          "project_promotion_blocks",
          "project_pr_previews",
          "project_pr_preview_limit",
          "project_pr_previews_forks",
          "project_pr_previews_forks_access",
          "project_fork_repositories",
          "project_guard_checks",
          "project_guard_strictness",
          "project_guard_production_approvals",
          "project_guard_staging_approvals",
          "project_guard_linear_history",
          "project_guard_signed_commits",
          "project_guard_protect_github_dir",
          "project_guard_pushers",
          "project_guard_blocks_promotion",
          "project_branding_by_clients",
        ],
      },
      {
        id: "health",
        keys: [
          "health_score",
          "health_weight_backups",
          "health_weight_restore_test",
          "health_weight_code_checks",
          "health_weight_errors",
          "health_weight_response_time",
          "health_weight_growth",
          "health_weight_certificate",
          "health_weight_odoo_version",
          "health_weight_updates",
          "health_weight_scheduled_actions",
          "health_backup_hours",
          "health_restore_test_days",
          "health_error_percent",
          "health_response_ms",
          "health_growth_percent",
          "health_certificate_days",
          "health_supported_odoo_versions",
          "health_green",
          "health_amber",
          "health_record_minutes",
          "health_history_days",
          "health_cache_minutes",
        ],
      },
      {
        id: "pushes",
        keys: [
          "push_settle_seconds",
          "push_settle_max_seconds",
          "push_settle_stages",
          "push_supersede_running",
          "push_commits_shown",
        ],
      },
      {
        id: "deployWindows",
        keys: [
          "deploy_windows_enabled",
          "deploy_window_timezone",
          "deploy_force_requires_reason",
          "deploy_force_roles",
          "deploy_window_check_seconds",
          "deploy_windows_apply_to",
        ],
      },
      {
        id: "codeChecks",
        keys: [
          "checks_enabled",
          "checks_default",
          "checks_locked",
          "checks_stages",
          "checks_for_maintainers",
          "checks_image",
          "checks_tool_versions",
          "checks_black_targets",
          "checks_pylint_enable",
          "checks_custom",
          "checks_cpus",
          "checks_memory_mb",
          "checks_pids",
          "checks_tmp_mb",
          "check_timeout_minutes",
          "checks_tests_timeout_minutes",
          "checks_output_kb",
          "checks_parallel",
          "checks_replace_older",
          "checks_fetch_network",
        ],
      },
      {
        id: "howMany",
        keys: ["max_instances", "max_instances_per_user", "create_cooldown_minutes", "max_initial_modules"],
      },
      {
        id: "capacity",
        keys: [
          "capacity_reserve_mb",
          "capacity_reserve_percent",
          "capacity_instance_memory_mb",
          "capacity_warning_percent",
          "max_running_instances",
          "max_running_non_production_per_user",
          "slot_store_wait_seconds",
          "capacity_queue",
        ],
      },
      {
        id: "containers",
        keys: [
          "odoo_memory_limit",
          "odoo_cpu_limit",
          "db_memory_limit",
          "db_cpu_limit",
          "container_pids_limit",
          "container_log_max_size",
          "container_log_max_files",
          "log_download_max_lines",
          "log_view_lines",
          "log_view_refresh_seconds",
          "drift_action",
          "drift_restore_parallel",
          "drift_restore_retry_minutes",
        ],
      },
      {
        id: "gateway",
        keys: ["gateway_max_upload_mb", "gateway_idle_timeout_seconds", "gateway_websocket_max_message_mb"],
      },
      { id: "odooOffer", keys: ["odoo_enabled"] },
      { id: "erpnext", keys: ["frappe_enabled"] },
    ],
  },
  {
    id: "resources",
    groups: [
      {
        id: "resourceRules",
        keys: [
          "resources_computed_limits",
          "resources_base_memory_mb",
          "resource_sizes",
          "resources_reservation_check",
          "capacity_overcommit",
        ],
      },
      {
        id: "rightSize",
        keys: [
          "right_size_advice",
          "right_size_period_days",
          "right_size_min_days",
          "right_size_min_days_production",
          "right_size_measured_percent",
          "right_size_margin_percent",
          "right_size_margin_percent_production",
          "right_size_nearly_full_percent",
          "right_size_saving_percent",
          "right_size_min_db_memory_mb",
          "right_size_min_odoo_cores",
          "right_size_min_db_cores",
        ],
      },
      {
        id: "storageQuotas",
        keys: [
          "storage_quota_gb_production",
          "storage_quota_gb_staging",
          "storage_quota_gb_development",
          "storage_warning_percent",
          "storage_measure_minutes",
        ],
      },
    ],
  },
  {
    id: "odoo",
    groups: [
      {
        id: "versions",
        keys: [
          "odoo_versions",
          "odoo_min_version",
          "prepull_images",
          "odoo_image_check_hours",
          "odoo_auto_update",
          "odoo_auto_update_production",
          "odoo_image",
          "postgres_image",
        ],
      },
      {
        id: "enterprise",
        keys: [
          "enterprise_source",
          "enterprise_path",
          "enterprise_git_url",
          "enterprise_git_branch",
          "enterprise_marker",
        ],
      },
      {
        id: "upgrades",
        keys: [
          "upgrade_methods",
          "openupgrade_repository",
          "openupgrade_refs",
          "openupgrade_lib",
          "upgrade_rollback_minutes",
          "upgrade_max_hours",
          "upgrade_rehearsal_keep_days",
          "upgrade_rehearsal_run_tests",
          "upgrade_rehearsals_kept",
          "upgrade_service_url",
        ],
      },
    ],
  },
  {
    id: "backups",
    groups: [
      {
        id: "backups",
        keys: [
          "daily_backups",
          "staging_daily_backups",
          "daily_backup_time",
          "timezone",
          "rollback_hours",
          "safe_updates",
          "update_stop_before_backup",
          "update_keep_undone_state",
          "update_keep_undone_days",
          "update_backup_retry_times",
          "update_backup_retry_minutes",
          "import_max_gb",
        ],
      },
      {
        id: "seamless",
        keys: [
          "seamless_updates_production",
          "seamless_updates_staging",
          "seamless_updates_development",
          "seamless_health_timeout_seconds",
          "seamless_drain_seconds",
          "seamless_schema_check",
          "seamless_upgrade_detection",
          "code_check_max_file_kb",
          "seamless_backup_code_only",
          "seamless_keep_previous_hours",
          "seamless_upgrade_mode_production",
          "seamless_upgrade_mode_staging",
          "seamless_upgrade_mode_development",
          "seamless_hold_seconds",
          "seamless_long_upgrade_minutes",
          "seamless_long_upgrade_action_production",
          "seamless_long_upgrade_action_staging",
          "seamless_long_upgrade_action_development",
          "seamless_fast_snapshot",
          "seamless_max_parallel",
          "seamless_memory_headroom_percent",
          "seamless_when_full_production",
          "seamless_when_full_staging",
          "seamless_when_full_development",
          "seamless_queue_max_wait_minutes",
        ],
      },
      {
        id: "backupSchedule",
        keys: [
          "backup_schedule_production",
          "backup_schedule_staging",
          "backup_schedule_development",
          "backup_time_production",
          "backup_time_staging",
          "backup_time_development",
          "backup_keep_hourly",
          "backup_delete_protect_hours",
          "backups_keep_before_update",
        ],
      },
      {
        id: "keepPolicy",
        keys: [
          "backup_retention",
          "backup_keep_daily",
          "backup_keep_weekly",
          "backup_keep_monthly",
          "backup_keep_week_start",
          "backup_keep_days_production",
          "backup_keep_days_other",
          "backup_keep_manual_days",
          "backup_keep_before_upgrade_days",
        ],
      },
      {
        id: "restoreToNew",
        keys: [
          "restore_to_new_instance",
          "restore_to_new_stages",
          "restore_to_new_name",
          "restore_to_new_date_format",
          "recreate_keep_data",
        ],
      },
      {
        id: "backupStorage",
        keys: [
          "backup_storage",
          "backup_storage_local_path",
          "backup_storage_encrypt",
          "backup_storage_bandwidth_kbps",
          "backup_storage_kinds",
          "backup_storage_keep_days",
        ],
      },
      {
        id: "restoreChecks",
        keys: [
          "restore_test_every_days",
          "restore_test_offsite",
          "restore_test_results_kept",
          "restore_preflight",
          "restore_space_margin_percent",
          "restore_min_free_memory_mb",
        ],
      },
      { id: "handoff", keys: ["project_handoff_export", "project_transfer", "full_export", "plan_end_notice_days"] },
      { id: "offsiteStorage", keys: ["offsite_backups", "offsite_provider"] },
      {
        id: "offsiteS3",
        keys: [
          "offsite_endpoint",
          "offsite_region",
          "offsite_bucket",
          "offsite_prefix",
          "offsite_addressing",
          "offsite_access_key_id",
          "offsite_secret_access_key",
        ],
      },
      {
        id: "offsiteSftp",
        keys: [
          "offsite_sftp_host",
          "offsite_sftp_port",
          "offsite_sftp_user",
          "offsite_sftp_password",
          "offsite_sftp_private_key",
          "offsite_sftp_host_key",
          "offsite_sftp_path",
        ],
      },
      { id: "offsiteWebdav", keys: ["offsite_webdav_url", "offsite_webdav_user", "offsite_webdav_password"] },
      {
        id: "offsiteGdrive",
        keys: [
          "offsite_gdrive_folder_id",
          "offsite_gdrive_service_account",
          "offsite_gdrive_client_id",
          "offsite_gdrive_client_secret",
          "offsite_gdrive_refresh_token",
        ],
      },
      {
        id: "offsiteRules",
        keys: ["offsite_other_stages", "offsite_kinds", "offsite_verify_days", "offsite_timeout_seconds"],
      },
      {
        id: "offsiteRetention",
        keys: [
          "offsite_keep_daily_production",
          "offsite_keep_monthly_production",
          "offsite_keep_daily_other",
          "offsite_keep_monthly_other",
        ],
      },
    ],
  },
  {
    id: "security",
    groups: [
      {
        id: "signIn",
        keys: [
          "require_second_factor",
          "super_admin_requires_authenticator",
          "totp_clock_window_steps",
          "second_factors",
          "session_idle_minutes",
          "session_max_hours",
          "confirm_window_minutes",
          "confirm_idle_minutes",
          "sign_in_pending_seconds",
          "sign_in_code_max_failures",
          "sign_in_code_window_minutes",
          "sign_in_confirms",
          "auth",
        ],
      },
      { id: "projectDeletion", keys: ["project_delete_with_instances", "project_delete_with_instances_role"] },
      {
        id: "openOdoo",
        keys: [
          "open_odoo_default_user",
          "open_odoo_confirm_non_production",
          "open_production_confirmation",
          "open_production_confirmation_locked",
        ],
      },
      { id: "submodules", keys: ["submodules_of_other_projects"] },
      {
        id: "signInWays",
        keys: [
          "sign_in_methods",
          "client_sign_in_methods",
          "email_code_sign_in",
          "email_code_sends_per_hour",
          "email_code_sends_per_hour_per_account",
          "github_sign_in",
          "github_sign_in_orgs",
          "github_sign_in_role",
          "github_sign_in_skips_second_factor",
          "github_access_from_repositories",
          "github_access_check_minutes",
          "github_read_role",
        ],
      },
      {
        id: "projectRoles",
        keys: [
          "project_access_model",
          "access_emails",
          "role_change_emails",
          "access_requests",
          "access_request_max_hours",
          "access_review",
          "access_review_days",
        ],
      },
      {
        id: "signInEmail",
        keys: [
          "sign_in_email",
          "sign_in_email_opt_out",
          "sign_in_email_when",
          "sign_in_known_devices",
          "device_cookie_days",
          "recovery_codes_count",
          "passkeys",
          "passkeys_max_per_account",
        ],
      },
      {
        id: "invitations",
        keys: [
          "invitation_hours",
          "invitation_password_fallback",
          "invitations_per_hour",
          "access_request_domains",
          "sub_address_policy",
          "sub_address_domains",
          "sub_address_separators",
        ],
      },
      {
        id: "requests",
        keys: [
          "rate_limit_reads_per_minute",
          "rate_limit_changes_per_minute",
          "rate_limiter",
          "max_concurrent_requests",
          "request_queue_seconds",
        ],
      },
      {
        id: "webShell",
        keys: [
          "shell_enabled",
          "shell_roles",
          "shell_production",
          "shell_psql_roles",
          "shell_psql_production_roles",
          "shell_root",
          "shell_pip_protect_system",
          "shell_requires_2fa",
          "shell_idle_minutes",
          "shell_max_minutes",
          "shell_max_per_user",
          "shell_max_per_instance",
          "shell_ticket_seconds",
        ],
      },
      {
        id: "shellRecordings",
        keys: ["shell_recording", "shell_recording_days", "shell_recording_max_mb", "shell_recordings_total_mb"],
      },
      {
        id: "accessRules",
        keys: [
          "access_rules_beta",
          "access_rules_geo_missing",
          "access_rules_geo_download",
          "access_rules_geo_url",
          "access_rules_geo_max_age_days",
          "access_rules_pass_hours",
          "access_rules_max_used_passes",
          "access_rules_show_ip",
          "access_rules_contact",
        ],
      },
      {
        id: "profiler",
        keys: [
          "profiler_enabled",
          "profiler_roles",
          "profiler_production",
          "profiler_max_minutes",
          "profiler_keep",
          "profiler_rate",
          "profiler_image",
          "audit_export_max_rows",
        ],
      },
    ],
  },
  {
    id: "domains",
    groups: [
      { id: "publicAddress", keys: ["exposure", "panel_domain", "public_host", "panel_managed_name"] },
      { id: "ownDomain", keys: ["tunnel_domain", "tunnel_token"] },
      { id: "customDomains", keys: ["custom_domains", "domain_dns_target", "domains_per_instance"] },
      {
        id: "certificates",
        keys: ["acme_directory", "acme_email", "certificate_renew_days", "certificate_retry_max_hours"],
      },
      {
        id: "checks",
        keys: ["domain_dns_timeout_seconds", "domain_http_probe", "domain_http_port", "domain_https_port"],
      },
      {
        id: "managedSubdomains",
        keys: ["managed_subdomains", "managed_subdomain_company", "managed_subdomains_check_minutes"],
      },
    ],
  },
  {
    id: "email",
    groups: [
      {
        id: "email",
        keys: [
          "mailer",
          "mail_from",
          "smtp_host",
          "smtp_port",
          "smtp_security",
          "smtp_username",
          "smtp_password",
          "mail_templates_dir",
          "mail_arabic_digits",
          "kubernetes_mail_egress",
        ],
      },
      {
        id: "mailCatcher",
        keys: [
          "mail_catcher_retention_days",
          "mail_catcher_max_messages",
          "mail_catcher_max_mb",
          "mail_catcher_max_message_mb",
          "mail_catcher_release",
        ],
      },
      {
        id: "mailChecks",
        keys: [
          "mail_inbound_test",
          "mail_inbound_domain",
          "mail_status_production",
          "mail_status_days",
          "mail_daily_limit",
        ],
      },
      {
        id: "productionMail",
        keys: ["production_mail_switch", "production_mail_stale_hours", "production_mail_block_alert_hours"],
      },
    ],
  },
  {
    id: "servers",
    groups: [
      {
        id: "servers",
        keys: [
          "server_name",
          "server_region",
          "servers_panel_url",
          "servers_join_code_minutes",
          "servers_heartbeat_seconds",
          "servers_offline_seconds",
          "servers_request_seconds",
          "servers_wait_minutes",
          "servers_package_retry_times",
          "servers_package_retry_seconds",
          "servers_package_retry_max_minutes",
          "servers_instances_kept",
          "servers_report_kb",
          "servers_log_entries_per_day",
        ],
      },
      { id: "moves", keys: ["move_max_backup_gb", "move_chunk_mb", "move_at_once", "move_health_seconds"] },
      { id: "costs", keys: ["server_monthly_cost", "cost_currency", "cost_per_environment"] },
    ],
  },
  {
    id: "alerts",
    groups: [
      { id: "recipients", keys: ["alerts", "alert_super_admins", "alert_emails"], test: "email" },
      {
        id: "superAdminMail",
        keys: [
          "super_admin_mail_updates",
          "super_admin_mail_plugins",
          "super_admin_mail_account_requests",
          "super_admin_mail_sub_addresses",
          "super_admin_mail_access_rules",
          "super_admin_mail_maintenance",
          "super_admin_mail_projects",
          "super_admin_mail_demo_requests",
        ],
      },
      { id: "jobs", keys: ["alert_job_failed", "alert_update_failed", "alert_backup_failed", "alert_drift"] },
      {
        id: "instancesServer",
        keys: [
          "alert_instance_down",
          "alert_instance_down_minutes",
          "alert_wait_for_modules",
          "stall_watch",
          "stall_minutes",
          "stall_cpu_percent",
          "stall_long_minutes",
          "stall_page_seconds",
          "stall_ask_where",
          "stall_end_program_minutes",
          "install_modules_max_minutes",
          "install_modules_quiet_minutes",
          "alert_public_link",
          "alert_public_link_minutes",
          "alert_memory",
          "alert_memory_minutes",
          "alert_disk",
          "alert_disk_free_percent",
          "alert_storage",
        ],
      },
      { id: "certificateAlerts", keys: ["alert_certificate", "alert_certificate_days"] },
      { id: "offsiteAlerts", keys: ["alert_offsite_failed", "alert_offsite_missing", "alert_offsite_missing_hours"] },
      {
        id: "howOften",
        keys: [
          "alert_recovery",
          "alert_quiet_minutes",
          "alert_digest",
          "alert_digest_time",
          "alert_webhook_timeout_seconds",
        ],
      },
      {
        id: "notificationCentre",
        keys: [
          "notifications_keep_days",
          "notifications_keep_items",
          "preferences_max_kb",
          "search_history_enabled",
          "search_history_default",
        ],
      },
      webhookGroup(1),
      webhookGroup(2),
      webhookGroup(3),
    ],
  },
  {
    id: "github",
    groups: [
      {
        id: "codeUpdates",
        keys: [
          "poll_minutes",
          "poll_with_pushes_minutes",
          "push_message_max_kb",
          "push_messages_per_minute",
          "push_look_again_seconds",
          "push_look_again_ceiling",
          "repository_setup_check_seconds",
          "repository_setup_check_minutes",
          "repository_list_wait_seconds",
          "repositories_without_project",
          "update_triggers",
          "github_webhook_secret",
        ],
      },
      {
        id: "branchFlows",
        keys: [
          "branch_merge_review",
          "branch_merge_pr_by_panel",
          "branch_merge_by_panel",
          "branch_merge_production_allowed",
          "branch_fork_suffix",
          "branch_production_switch",
          "branch_production_switch_maintenance",
          "project_address_rename",
          "old_address_redirect_days",
          "address_check_timeout_seconds",
        ],
      },
    ],
  },
  {
    id: "marketplace",
    groups: [
      {
        id: "askAi",
        keys: [
          "ask_ai_enabled",
          "ask_ai_who",
          "ask_ai_questions_per_month",
          "ask_ai_tokens_per_month",
          "ask_ai_tokens_per_question",
          "ask_ai_seconds",
          "ask_ai_requests",
          "ask_ai_file_calls",
          "ask_ai_per_person_hour",
          "ask_ai_running",
          "ask_ai_log_lines",
          "ask_ai_keep_days",
        ],
      },
      {
        id: "pluginRequests",
        keys: ["plugin_http_timeout_seconds", "plugin_http_request_kb", "plugin_http_answer_kb"],
      },
      {
        id: "mcp",
        keys: ["mcp_enabled", "mcp_plugin", "mcp_requests_per_minute", "mcp_stream_seconds", "mcp_max_streams"],
      },
      { id: "pluginServices", keys: ["plugin_log_lines", "plugin_wait_seconds"] },
    ],
  },
  {
    id: "plan",
    groups: [
      {
        id: "premium",
        keys: [
          "premium_auto_install",
          "premium_check_hours",
          "premium_retry_minutes",
          "premium_watch_minutes",
          "premium_binding_renew_days",
          "premium_max_package_mb",
          "public_ipv4",
          "public_ipv6",
        ],
      },
    ],
  },
  {
    id: "support",
    groups: [
      { id: "supportAccess", keys: ["support_access", "support_access_max_hours"] },
      {
        id: "topologyShare",
        keys: ["share_topology_with_sudoo", "topology_include_names", "topology_interval_seconds"],
      },
    ],
  },
  {
    id: "clients",
    groups: [
      { id: "portalAddress", keys: ["portal_domain", "portal_name"] },
      {
        id: "clientSwitch",
        keys: [
          "client_open_hours",
          "client_open_max_hours",
          "client_request_hours",
          "client_request_max_hours",
          "client_request_expire_hours",
          "client_emergency_access",
          "client_emergency_minutes",
          "client_confirmations",
          "client_confirm_minutes",
          "client_closing",
          "project_locks",
          "branch_locks",
          "closed_projects_shut",
          "closed_shut_super_admin",
          "lock_reason_min",
        ],
      },
    ],
  },
  {
    id: "maintenance",
    groups: [
      {
        id: "maintenanceWindows",
        keys: [
          "maintenance_default_window",
          "maintenance_default_days",
          "maintenance_tonight_time",
          "maintenance_weekend_day",
          "maintenance_choose_hours",
          "maintenance_cutoff_hours",
          "maintenance_lead_minutes",
        ],
      },
      {
        id: "maintenanceRuns",
        keys: [
          "maintenance_reminder_hours",
          "maintenance_remind_clients",
          "maintenance_client_choice",
          "maintenance_backup_first",
          "maintenance_update_wait_hours",
        ],
      },
      {
        id: "panelUpdates",
        keys: ["update_release_source", "update_release_repo", "update_auto_rule", "update_auto_major"],
      },
    ],
  },
  {
    id: "sales",
    groups: [
      {
        id: "salesOrders",
        keys: [
          "sales_lease_grace_hours",
          "orders_separate_approvers",
          "orders_install_on_approval",
          "sales_company_heads_max",
          "sales_trial_days",
        ],
      },
      {
        id: "salesDemos",
        keys: [
          "demo_minutes",
          "demo_slot_minutes",
          "demo_days_ahead",
          "demo_reminder_hours",
          "demo_working_hours",
          "demo_instance_days",
          "demo_sources",
          "demo_ready_email",
        ],
      },
      {
        id: "salesSubscriptions",
        keys: [
          "subscription_reminder_days",
          "subscription_daily_reminders",
          "subscription_end_action",
          "subscription_check_minutes",
          "subscription_retention_days",
        ],
      },
      { id: "salesSuggestions", keys: ["suggestions_enabled"] },
    ],
  },
  {
    id: "advanced",
    groups: [
      {
        id: "monitoring",
        keys: [
          "metrics_interval_seconds",
          "container_list_seconds",
          "metrics_history_days",
          "metrics_raw_hours",
          "metrics_five_minute_hours",
          "metrics_write_seconds",
          "cloudflared_image",
        ],
      },
      {
        id: "stayingUp",
        keys: [
          "plugin_failure_limit",
          "background_restart_seconds",
          "background_restart_max_seconds",
          "background_queue_max",
          "job_command_max_hours",
        ],
      },
    ],
  },
  { id: "about", groups: [] },
];
export const STAGES: Stage[] = ["production", "staging", "development"];
/** The Resources tab: two tables, a row per setting and a column per stage (setting `<row>_<stage>` for the
 *  priority weights, `<stage>_<row>` for the default limits). */
export const PRIORITY_ROWS = [
  "priority_cpu_weight",
  "priority_memory_reservation",
  "priority_db_memory_reservation",
  "priority_oom_score",
] as const;
export const priorityKey = (row: string, stage: Stage) => `${row}_${stage}`;
export const limitKey = (row: string, stage: Stage) => `${stage}_${row}`;
export const maximumKey = (row: string) => `resources_max_${row}`;
export const RESOURCE_KEYS = [
  ...PRIORITY_ROWS.flatMap((row) => STAGES.map((stage) => priorityKey(row, stage))),
  ...RESOURCE_KNOBS.flatMap((row) => STAGES.map((stage) => limitKey(row, stage))),
  ...RESOURCE_KNOBS.map(maximumKey),
];
export const TAB_IDS = new Set<string>(TABS.map((t) => t.id));

/** Shown with the connection to the marketplace, above the tab's groups. */
export const MARKETPLACE_KEYS = ["marketplace", "marketplace_recommended_above"];

export const KNOWN = new Set<string>([
  ...TABS.flatMap((t) => t.groups.flatMap((g) => g.keys)),
  ...MARKETPLACE_KEYS,
  "licence_required_version",
  "link_deadline_days",
  ...RESOURCE_KEYS,
]);
export const keysOfTab = (tab: (typeof TABS)[number], other: string[]) => [
  ...tab.groups.flatMap((g) => g.keys),
  ...(tab.id === "marketplace" ? MARKETPLACE_KEYS : []),
  ...(tab.id === "resources" ? RESOURCE_KEYS : []),
  ...(tab.id === "advanced" ? other : []),
  ...(tab.id === "about" ? ["licence_required_version", "link_deadline_days"] : []),
];
