# The app is plain HTML, CSS and JavaScript modules: no build step, no Node.js.
FROM nginx:1.27-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY index.html app.css /usr/share/nginx/html/
COPY js /usr/share/nginx/html/js

EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s --retries=3 CMD wget -q -O /dev/null http://127.0.0.1/healthz || exit 1
