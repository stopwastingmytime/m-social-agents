import psycopg2
from flask import Flask, jsonify, request

app = Flask(__name__)

DB = dict(
    host="127.0.0.1",
    dbname="appdb",
    user="appuser",
    password="apppass",
)


def conn():
    return psycopg2.connect(**DB)


@app.route("/health")
def health():
    return jsonify(status="ok")


@app.route("/users")
def users():
    with conn() as c, c.cursor() as cur:
        cur.execute("SELECT id, email, is_test, bonus FROM users ORDER BY id")
        rows = cur.fetchall()
    return jsonify([{"id": r[0], "email": r[1], "is_test": r[2], "bonus": r[3]} for r in rows])


@app.route("/users/<int:uid>/bonus", methods=["POST"])
def add_bonus(uid):
    amount = int(request.json.get("amount", 0))
    with conn() as c, c.cursor() as cur:
        cur.execute("UPDATE users SET bonus = bonus + %s WHERE id = %s RETURNING bonus", (amount, uid))
        row = cur.fetchone()
    if not row:
        return jsonify(error="not found"), 404
    return jsonify(id=uid, bonus=row[0])


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
