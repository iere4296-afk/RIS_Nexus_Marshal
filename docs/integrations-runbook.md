# Integrations Runbook — Live Gate Requirements

Every external provider ships behind a **mock adapter** with a per `provider + scope` gate stored
in `provider_connections` (admin UI → Administration → Integration gates). A gate can only be
enabled by an ADMIN after the credentials below exist in the deployment secret store — never in
the repository. AI extraction and all payment transfers remain advisory/human-approved even when
gates are live.

## Microsoft Graph — Outlook booking intake (M02)

| Requirement | Detail |
|---|---|
| Microsoft Entra app registration | Single-tenant app for The Kreative Company |
| Company approval | Tenant admin consent for the scopes below |
| API permissions (application) | `Mail.Read` (shared booking mailbox), `Mail.Send`, `MailboxSettings.Read` |
| Secrets | Client secret in vault → mounted as env var; certificate auth preferred |
| Infrastructure | Dedicated shared mailbox (e.g. bookings@…) monitored by the intake job |

## Microsoft Graph — Teams live exams (M11)

| Requirement | Detail |
|---|---|
| Licences | Teams licences for exam resource accounts |
| API permissions | `OnlineMeetings.ReadWrite` (or `VirtualEvents.ReadWrite`), `Calendars.ReadWrite` for resource accounts |
| Company approval | Policy sign-off for recording exams; recording retention notice to students |

## Microsoft Graph — OneDrive/SharePoint recordings (M12)

| Requirement | Detail |
|---|---|
| API permissions | `Sites.Read.All` or `Files.Read.All` (app-only) on the exam recording site |
| Infrastructure | Known document library per centre; retention labels |
| Company approval | Data-residency confirmation ( recordings must stay in approved region) |

## Intune / Android Enterprise — device MDM (M10)

| Requirement | Detail |
|---|---|
| Licence | Intune (or compatible MDM) licence per device |
| API permissions | `DeviceManagementManagedDevices.Read.All`, `DeviceManagementConfiguration.Read.All` |
| Company approval | Enrolment of company exam phones; compliance policy sign-off |

## AI speech processing — transcription/translation (M13)

| Requirement | Detail |
|---|---|
| Contract | Approved provider (Azure Speech / OpenAI / other) with DPA |
| Keys | API keys in vault only |
| **Hard constraint** | No TFNs, recordings, invoice or bank data may leave the tenant without explicit written approval; default is mock/synthetic |

## WhatsApp Business — candidate notifications (M26)

| Requirement | Detail |
|---|---|
| Meta approval | WhatsApp Business Account + template approvals |
| Keys | WABA token + phone number id in vault |
| Fallback | Email/SMS adapter optional; no-send enforced in demo mode |

## Bank transfers / payment execution (M24)

| Requirement | Detail |
|---|---|
| Finance approval | Explicit policy that transfers are executed by humans outside the system (export file only) |
| Reconciliation | Bank statement file / SFTP access read-only; transfer references scoped per allocation |

## RTA result feed (M15)

| Requirement | Detail |
|---|---|
| Authority approval | Access to official result publication (file feed or portal export) |
| Fallback | Manual CSV upload via Admin → Results import (staged, dry-run first) |

## Enabling a gate

1. Provision credentials/permissions above into the deployment secret store.
2. `POST /v1/admin/integrations/{provider}/{scope}/enable` with the admin account.
3. `POST /v1/admin/integrations/{provider}/{scope}/test` — must report healthy.
4. The UI reflects `mode=LIVE`; audit events record who enabled and when.
