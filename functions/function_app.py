"""Azure Functions entry point.

The same package is deployed twice. ``APP_ROLE`` decides which functions an app
has, so that the app with a public endpoint has no rights on VMs, and the app
that manages VMs has no public endpoint.
"""

import logging
import os
from datetime import UTC, datetime

import azure.functions as func

from ghrunners import services
from ghrunners.config import load_settings

app = func.FunctionApp()
role = os.environ.get("APP_ROLE", "")

logging.getLogger("azure").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)

if role == "webhook":
    from ghrunners import webhook

    @app.function_name("webhook")
    @app.route(route="webhook", methods=["POST"], auth_level=func.AuthLevel.ANONYMOUS)
    def webhook_function(req: func.HttpRequest) -> func.HttpResponse:
        response = webhook.handle(
            load_settings(),
            services.webhook_secret()(),
            services.queue(),
            req.headers,
            req.get_body(),
        )
        return func.HttpResponse(response.body, status_code=response.status)

elif role == "control-plane":
    from ghrunners import pool, scale_down, scale_up
    from ghrunners.messages import ScaleUpMessage, TerminateMessage

    @app.function_name("scale_up")
    @app.service_bus_queue_trigger(
        arg_name="messages",
        queue_name="%SCALE_UP_QUEUE%",
        connection="ServiceBus",
        cardinality=func.Cardinality.MANY,
        is_sessions_enabled=True,
    )
    def scale_up_function(messages: list[func.ServiceBusMessage]) -> None:
        scale_up.scale_up(
            load_settings(),
            services.github(),
            services.compute(),
            services.launcher(),
            services.queue(),
            [ScaleUpMessage.from_json(message.get_body()) for message in messages],
        )

    @app.function_name("terminate")
    @app.service_bus_queue_trigger(
        arg_name="message", queue_name="%TERMINATE_QUEUE%", connection="ServiceBus"
    )
    def terminate_function(message: func.ServiceBusMessage) -> None:
        scale_down.terminate(services.compute(), TerminateMessage.from_json(message.get_body()))

    @app.function_name("scale_down")
    @app.timer_trigger(arg_name="timer", schedule="%SCALE_DOWN_SCHEDULE%")
    def scale_down_function(timer: func.TimerRequest) -> None:
        scale_down.scale_down(
            load_settings(), services.github(), services.compute(), datetime.now(UTC)
        )

    @app.function_name("pool")
    @app.timer_trigger(arg_name="timer", schedule="%POOL_SCHEDULE%")
    def pool_function(timer: func.TimerRequest) -> None:
        pool.top_up(
            load_settings(),
            services.github(),
            services.compute(),
            services.launcher(),
            datetime.now(UTC),
        )

else:
    raise RuntimeError(f"APP_ROLE must be 'webhook' or 'control-plane', not {role!r}")
