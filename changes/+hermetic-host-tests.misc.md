Two tests no longer depend on the host: the run-folder read-only test holds under any umask, and the rootless runc wrapper test waits for the fake daemon instead of racing it on a loaded node.
