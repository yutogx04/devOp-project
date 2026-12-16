FROM nginx:1.27-alpine

# Only substitute our own variables so nginx's $uri, $host, ... stay untouched
ENV NGINX_ENVSUBST_FILTER="^(API_URL|AUTH_URL)$"

COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY index.html    /usr/share/nginx/html/index.html
COPY login.html    /usr/share/nginx/html/login.html
COPY register.html /usr/share/nginx/html/register.html
COPY auth.css      /usr/share/nginx/html/static/auth.css
