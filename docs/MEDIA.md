# Media (team and event photos and videos) on Supabase Storage

Code: `society/storage.py` (REST client), `society/media_rules.py` (limits, path generation), `society/media_views.py` + `society/media_urls.py` (API), `society/models.py` (`MediaAsset`), `society/permissions.py` (`require_staff`), `frontend/ts/media/upload.ts` (browser side). Wired into Admin > Memories (gallery photos and videos) and Admin > Team (profile photos, see the last section but one).

## Setup

1. Supabase project: note the project URL and the **service_role** key (Project Settings, API). The service-role key is server-only: put it in `.env` / Vercel env as `SUPABASE_SERVICE_ROLE_KEY`, never in a `VITE_*` variable.
2. Env vars (see `.env.example`): `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_MEDIA_BUCKET` (default `society-media`), `SUPABASE_PRIVATE_BUCKET` (default `society-private`). Optional: `SUPABASE_ANON_KEY` (public key, sent as `apikey` on browser uploads if the gateway requires it) and `SUPABASE_TUS_ENDPOINT` (override of the derived upload URL).
3. Create the buckets: `python manage.py setup_storage` (idempotent: creates, or updates the settings of an existing bucket).
   - media bucket: public read, `file_size_limit` = the video limit (`MEDIA_VIDEO_MAX_MIB`, default 150 MiB, 50 on the Supabase Free plan), MIME types `image/jpeg, image/png, image/webp, image/gif, image/avif, video/mp4, video/webm`.
   - private bucket: not public, 10 MiB, `application/pdf, image/png, image/jpeg` (for certificates and other private documents; read only through `create_signed_download_url`).
   - Dashboard alternative: Storage > New bucket, set Public (media only), size limit and allowed MIME types by hand.
4. `python manage.py migrate`. The **Admin** and **Organiser** roles (created by `migrate`) get `society.manage_media` and `society.manage_team`; superusers have both implicitly; **Check-in volunteer** gets neither. Before 2026-12-16 only superusers held `manage_media` (security-retest R12); the roles now carry it, and re-running `migrate` re-applies it.

## Limits (server is the authority; `upload.ts` pre-checks the same numbers)

Photos JPG/JPEG, PNG, WebP, GIF, AVIF up to 10 MB; videos MP4, WebM up to 150 MB. Empty files, extension/MIME mismatch, unknown category or event, caption over 120 or alt text over 150 characters are rejected with 400 and per-field messages. Alt text is dropped for videos. Display names are sanitised.

**Free-plan dependency (recorded, limits not lowered):** the Supabase Free plan has a global 50 MB file limit and a bucket limit cannot exceed it. 150 MiB videos need a paid plan with the global limit raised in Storage Settings. On Free, `setup_storage` or the first large upload will be refused by Supabase; `setup_storage` prints a hint.

## API (`/api/v1/media/`)

| Method and path | Who | Purpose |
|---|---|---|
| `POST sign/` | staff | validate, create a `pending` row, return `{asset_id, bucket, path, token, endpoint, chunk_size: 6291456, apikey}` |
| `POST complete/` | staff | `{asset_id}`: HEAD the object, require size and content type to equal what was declared, then `ready` (idempotent). Missing object: 409 (row stays pending). Mismatch: 422 and object and row are removed. |
| `DELETE <id>/` | staff | delete the storage object first (502 and keep the row if that fails), then the row |
| `GET /` | public | ready assets only. Filters: `category`, `kind`, `event` (`none` or id), `limit` (max 200), `offset`. Public URLs, no staff fields. `Cache-Control: public, max-age=60, s-maxage=60, stale-while-revalidate=300` |
| `GET staff/` | staff | everything including `pending`, `original_name`, `size_bytes`; `private, no-store` |

Errors are `{"error": code, "message": text, "fields": {...}}`. Session auth, so CSRF applies: send `X-CSRFToken` (done in `upload.ts`). The storage path is chosen by the server: `media/<yyyy>/<uuid32>.<ext>` or `events/<event_id>/<uuid32>.<ext>`; the extension comes from the validated MIME type; any path in the request body is ignored.

## How a direct resumable upload works

1. Browser calls `sign/`. Server stores the pending row, asks Storage `POST /object/upload/sign/{bucket}/{path}` with the service-role key, and returns only the short-lived token.
2. Browser uploads with `tus-js-client` straight to `https://<ref>.storage.supabase.co/storage/v1/upload/resumable/sign` with header `x-signature: <token>`, metadata `bucketName`, `objectName`, `contentType`, `cacheControl`, chunk size exactly 6 MiB, retry delays 0/3/5/10/20 s. Vercel never carries the file (serverless body limits do not matter). Cross-session resume is deliberately off, because every attempt has a new server-chosen path.
3. Browser calls `complete/`; the server verifies before the file becomes visible.

### Endpoints used by `society/storage.py` (all under `{SUPABASE_URL}/storage/v1`, headers `Authorization: Bearer <service key>` and `apikey`)

`GET /bucket/{id}`, `POST /bucket`, `PUT /bucket/{id}`, `POST /object/upload/sign/{bucket}/{path}` (response `{url, token}`), `HEAD /object/authenticated/{bucket}/{path}` (size from `Content-Length`, type from `Content-Type`), `DELETE /object/{bucket}` with `{"prefixes":[...]}`, `POST /object/sign/{bucket}/{path}` with `{"expiresIn": seconds}` (response `{signedURL}`, relative to `/storage/v1`), public read `/object/public/{bucket}/{path}` (built locally).

Sources read on 2026-12-08: Supabase docs (resumable uploads, standard uploads, creating buckets) and the `supabase/storage` source (`routes/object/getSignedUploadURL.ts`, `routes/bucket/createBucket.ts`, `routes/object/deleteObjects.ts`, `routes/object/getSignedURL.ts`, `routes/object/getObjectInfo.ts`, `routes/tus/index.ts`, `routes/tus/lifecycle.ts`). The docs say to send the `createSignedUploadUrl` token in `x-signature` but do not name the URL. The storage source registers the signed TUS routes under a `/sign` prefix of the resumable path, without JWT auth, and `verifySignedUploadRequest` reads only `x-signature`; hence `.../upload/resumable/sign` and no `Authorization` header.

## RLS and policies

Do not add `storage.objects` INSERT/UPDATE/DELETE policies for `anon` or `authenticated`: with none, browsers cannot write anything directly. Writes happen only (a) with a signed upload token minted by this server after staff authorisation, or (b) by the server with the service-role key (which bypasses RLS). The public media bucket allows anonymous reads of objects by URL only; listing is not exposed (no SELECT policy). The private bucket has no public access.

## Cleanup

- `python manage.py purge_pending_media [--hours 24] [--dry-run]` deletes rows still `pending` after N hours together with any partial object. Schedule it daily (Vercel Cron calling a protected job once the cron story is built, or run by hand).
- Deleting a `MediaAsset` row by any route (view, admin, cascade) removes its storage object after commit (`pre_delete` signal). A failure there is logged, not raised: look for "Could not delete storage object" in logs.
- Signed upload tokens cannot be revoked individually (rotate the URL signing key to revoke all).

## Event link (`event_id`)

**Done.** `MediaAsset.event` is a real `ForeignKey("events.Event", null=True, blank=True, on_delete=CASCADE, related_name="media")` (migration `society/0002_media_event_fk`, which depends on `events/0001_initial`). The column and the attribute are still `event_id`, so API output and `event_id=` filters did not change. Deleting an event cascades its media rows and the `pre_delete` signal removes the stored files. `sign/` still checks the event exists before authorizing an upload.

The migration drops the old bigint column and adds the foreign key, so any event links stored before it are lost. That is harmless here because nothing was deployed. If you ever apply it to a database that already holds linked media, first copy the ids into a temporary column and restore them after the migration.

## Team members and profile photos (`/api/v1/team/`)

The Our Team page is rendered by the server from the `TeamMember` table (`society/views.py` builds the groups, `templates/partials/team_card.html` draws a card), so a saved change shows on the next page load. Groups appear in this order: **Chairperson, Elective members, Selected members, Volunteers**; inside a group by `position`, then id. A group with nobody published in it keeps its `[...]` placeholder cards (1, 3, 5 and 4 of them), so nothing real is invented. If the table cannot be read the page still loads, with the placeholders.

| Method and path | Who | Purpose |
|---|---|---|
| `GET /` | `manage_team` | all members (hidden ones too) in page order, plus the group list; `private, no-store` |
| `POST /` | `manage_team` | `{group, name, role?, bio?, position?, published?, photo_id?}`; no `position` puts the person last in the group |
| `PATCH <id>/` | `manage_team` | any of those fields; changing or clearing `photo_id` deletes the old profile photo |
| `DELETE <id>/` | `manage_team` | removes the person and their profile photo (unless another card still uses it) |

Limits: name 80, role 80, bio 300 characters; position 0 to 9999. Control and bidi characters are stripped. A photo is attached by `photo_id` and must be a `ready` **image** with category `prof`.

Profile photos use the normal upload flow with category `prof`. They are excluded from the public `GET /api/v1/media/` list (they never appear in Team memories); the Memories tab lists them (so a stray one can be deleted) but does not offer `prof` as an upload group. If the Team tab's save fails after the photo uploaded, it deletes that photo again. Deleting a profile photo from Memories leaves the card in place with initials instead of a picture.

## Not verifiable without a real Supabase project

- The signed TUS URL (`/upload/resumable/sign`) and that no `Authorization` header is needed. Fallback if refused: send `Authorization: Bearer <SUPABASE_ANON_KEY>` and/or `apikey` (the server already returns `apikey` when `SUPABASE_ANON_KEY` is set), or set `SUPABASE_TUS_ENDPOINT`.
- That `HEAD /object/authenticated/...` returns `Content-Length`/`Content-Type` for a just-uploaded object, and that missing objects answer 400 or 404 (both treated as missing).
- Token lifetime (storage config, not documented), the exact TUS CORS behaviour from your site origin, the 400-versus-409 reply for an existing bucket (the client avoids it by GET then POST or PUT), and the 150 MiB limit on your plan.
- The browser flow (`upload.ts` against real Storage) has been typechecked, bundled and its pure helpers exercised in Node, but never run against a server.
