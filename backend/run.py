from werkzeug.serving import is_running_from_reloader

from app import create_app
from banner import MESSAGE
from config import Config

socketio, app = create_app(Config)

if __name__ == "__main__":
    if not is_running_from_reloader():
        print(MESSAGE, flush=True)
    socketio.run(app, debug=Config.DEBUG)
