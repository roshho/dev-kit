FROM postgres:18-alpine@sha256:160c9d77c84f677c94b26bd4756374f9e5a482a2d225b727776e4d8ad864bf58
# The upstream entrypoint uses gosu solely to switch to the postgres user.
# Use Alpine's privilege-drop utility with the same entrypoint invocation.
RUN rm /usr/local/bin/gosu
RUN apk add --no-cache 'su-exec=0.3-r0' \
    && ln -s "$(command -v su-exec)" /usr/local/bin/gosu
