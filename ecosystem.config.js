module.exports = {
  apps: [
    {
      name: "voryx-api",
      cwd: "./backend",
      script: "venv/bin/uvicorn",
      interpreter: "none",
      args: "app.main:app --host 127.0.0.1 --port 5020 --workers 1",
      max_memory_restart: "400M",
      env: {
        APP_ENV: "production",
      },
    },
  ],
};
