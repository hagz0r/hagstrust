-- Seed data for local development. Idempotent.

INSERT INTO tenants (id, slug, display_name, opt_in_global_network)
VALUES ('00000000-0000-0000-0000-000000000001', 'local', 'Local Tenant', false)
ON CONFLICT (slug) DO NOTHING;

INSERT INTO games (key, display_name, adapter_version)
VALUES ('cs2', 'Counter-Strike 2', 'cs2_adapter.v1')
ON CONFLICT (key) DO NOTHING;

INSERT INTO platforms (key, display_name)
VALUES ('local', 'Local')
ON CONFLICT (key) DO NOTHING;

INSERT INTO integrations (tenant_id, game_key, platform_key, enabled)
SELECT t.id, 'cs2', 'local', true
FROM tenants t
WHERE t.slug = 'local'
ON CONFLICT (tenant_id, game_key, platform_key) DO NOTHING;
