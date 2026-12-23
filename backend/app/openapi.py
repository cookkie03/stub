"""Print the OpenAPI description of the routes that declare their answer (D059): `npm run types` turns it into TypeScript."""
import json

from fastapi import FastAPI
from fastapi.routing import APIRoute
from pydantic import BaseModel

from .api import library, library_facets

ROUTERS = (library.router, library_facets.router)


def typed_routes() -> list[APIRoute]:
    return [route for router in ROUTERS for route in router.routes
            if isinstance(route, APIRoute) and isinstance(route.response_model, type) and issubclass(route.response_model, BaseModel)]


if __name__ == "__main__":
    app = FastAPI(title="Stub")
    app.router.routes = typed_routes()
    print(json.dumps(app.openapi()))
