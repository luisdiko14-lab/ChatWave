BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS servers (
 id TEXT PRIMARY KEY, name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 80),
 description TEXT NOT NULL DEFAULT '', owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS server_members (
 server_id TEXT NOT NULL REFERENCES servers(id) ON DELETE CASCADE,
 user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 nickname TEXT, joined_at TEXT NOT NULL, PRIMARY KEY(server_id,user_id)
);
CREATE TABLE IF NOT EXISTS server_roles (
 id TEXT PRIMARY KEY, server_id TEXT NOT NULL REFERENCES servers(id) ON DELETE CASCADE,
 name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 50), permissions TEXT NOT NULL DEFAULT '[]',
 position INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, UNIQUE(server_id,name)
);
CREATE TABLE IF NOT EXISTS server_member_roles (
 server_id TEXT NOT NULL, user_id TEXT NOT NULL, role_id TEXT NOT NULL REFERENCES server_roles(id) ON DELETE CASCADE,
 PRIMARY KEY(server_id,user_id,role_id),
 FOREIGN KEY(server_id,user_id) REFERENCES server_members(server_id,user_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS server_channels (
 id TEXT PRIMARY KEY, server_id TEXT NOT NULL REFERENCES servers(id) ON DELETE CASCADE,
 name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 80),
 kind TEXT NOT NULL CHECK(kind IN ('text','voice')), topic TEXT NOT NULL DEFAULT '',
 position INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS server_bots (
 id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 60), description TEXT NOT NULL DEFAULT '',
 token_hash TEXT NOT NULL, permissions TEXT NOT NULL DEFAULT '[]',
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS server_bot_installs (
 server_id TEXT NOT NULL REFERENCES servers(id) ON DELETE CASCADE,
 bot_id TEXT NOT NULL REFERENCES server_bots(id) ON DELETE CASCADE,
 installed_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 permissions TEXT NOT NULL DEFAULT '[]', installed_at TEXT NOT NULL,
 PRIMARY KEY(server_id,bot_id)
);
CREATE INDEX IF NOT EXISTS idx_server_members_user ON server_members(user_id,server_id);
CREATE INDEX IF NOT EXISTS idx_server_channels_server ON server_channels(server_id,position);
INSERT OR IGNORE INTO schema_migrations(version) VALUES ('003_create_servers_roles_bots.sql');
COMMIT;
