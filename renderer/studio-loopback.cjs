const {Server} = require('node:net');

const listen = Server.prototype.listen;

Server.prototype.listen = function (options, ...args) {
  if (typeof options === 'function') {
    args.unshift(options);
    options = {port: 0};
  } else if (options == null || Number.isInteger(options)) {
    options = {port: options ?? 0, host: typeof args[0] === 'string' ? args.shift() : undefined};
  }

  // Forward only TCP options, never an inherited descriptor or server handle.
  if (!options || !Number.isInteger(options.port)) {
    throw new Error('Studio preview requires a TCP port to bind to loopback');
  }
  const {port, host} = options;
  const loopback = host === '::' || host === '::1' ? '::1' : '127.0.0.1';
  return listen.call(this, {port, host: loopback}, ...args);
};
