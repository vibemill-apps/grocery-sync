import os
import json
import requests
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, date
from functools import wraps

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-secret-change-in-production')

# Database setup
DATABASE_URL = os.environ.get('DATABASE_URL', 'sqlite:///grocery_list.db')
app.config['SQLALCHEMY_DATABASE_URI'] = DATABASE_URL
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

# Grocery API key (from environment)
GROCERY_API_KEY = os.environ.get('GROCERY_API_KEY', '')

# ---------- Models ----------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    display_name = db.Column(db.String(80), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class GroceryItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    quantity = db.Column(db.String(50), default='1')
    category = db.Column(db.String(100), default='Other')
    notes = db.Column(db.String(500), default='')
    added_by_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    claimed_by_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    purchased = db.Column(db.Boolean, default=False)
    purchased_by_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships
    added_by = db.relationship('User', foreign_keys=[added_by_id], backref='added_items')
    claimed_by = db.relationship('User', foreign_keys=[claimed_by_id], backref='claimed_items')
    purchased_by = db.relationship('User', foreign_keys=[purchased_by_id], backref='purchased_items')

# ---------- Auth helpers (session-based, no passwords) ----------
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def get_current_user():
    if 'user_id' in session:
        return User.query.get(session['user_id'])
    return None

# ---------- Routes ----------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        name = request.form.get('display_name', '').strip()
        if not name:
            flash('Please enter a name.')
            return render_template('login.html')
        # Find or create user
        user = User.query.filter_by(display_name=name).first()
        if not user:
            user = User(display_name=name)
            db.session.add(user)
            db.session.commit()
        session['user_id'] = user.id
        flash(f'Welcome, {user.display_name}!')
        return redirect(url_for('index'))
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('user_id', None)
    flash('You have been logged out.')
    return redirect(url_for('login'))

@app.route('/')
@login_required
def index():
    user = get_current_user()
    # Filter logic
    filter_type = request.args.get('filter', 'all')
    sort_by = request.args.get('sort', 'category')
    
    if filter_type == 'unclaimed':
        items = GroceryItem.query.filter_by(purchased=False, claimed_by_id=None).all()
    elif filter_type == 'claimed':
        items = GroceryItem.query.filter_by(purchased=False).filter(GroceryItem.claimed_by_id.isnot(None)).all()
    elif filter_type == 'purchased':
        items = GroceryItem.query.filter_by(purchased=True).all()
    else:
        items = GroceryItem.query.all()
    
    # Sort logic
    if sort_by == 'name':
        items.sort(key=lambda x: x.name.lower())
    elif sort_by == 'category':
        items.sort(key=lambda x: x.category)
    elif sort_by == 'recent':
        items.reverse()
    
    users = User.query.all()
    return render_template('index.html', items=items, users=users, current_user=user, filter=filter_type, sort=sort_by)

@app.route('/items/add', methods=['POST'])
@login_required
def add_item():
    user = get_current_user()
    name = request.form.get('name', '').strip()
    quantity = request.form.get('quantity', '1').strip()
    category = request.form.get('category', 'Other').strip()
    notes = request.form.get('notes', '').strip()
    
    if not name:
        flash('Item name is required.')
        return redirect(url_for('index'))
    
    item = GroceryItem(
        name=name,
        quantity=quantity,
        category=category if category else 'Other',
        notes=notes,
        added_by_id=user.id
    )
    db.session.add(item)
    db.session.commit()
    flash(f'"{item.name}" added to the list!')
    return redirect(url_for('index'))

@app.route('/items/<int:item_id>/claim', methods=['POST'])
@login_required
def claim_item(item_id):
    user = get_current_user()
    item = GroceryItem.query.get_or_404(item_id)
    if item.claimed_by_id is None:
        item.claimed_by_id = user.id
        db.session.commit()
        flash(f'You claimed "{item.name}".')
    else:
        flash(f'"{item.name}" is already claimed by {item.claimed_by.display_name}.')
    return redirect(url_for('index'))

@app.route('/items/<int:item_id>/unclaim', methods=['POST'])
@login_required
def unclaim_item(item_id):
    user = get_current_user()
    item = GroceryItem.query.get_or_404(item_id)
    if item.claimed_by_id == user.id:
        item.claimed_by_id = None
        db.session.commit()
        flash(f'You unclaimed "{item.name}".')
    else:
        flash('You can only unclaim items you claimed.')
    return redirect(url_for('index'))

@app.route('/items/<int:item_id>/purchase', methods=['POST'])
@login_required
def purchase_item(item_id):
    user = get_current_user()
    item = GroceryItem.query.get_or_404(item_id)
    item.purchased = True
    item.purchased_by_id = user.id
    db.session.commit()
    flash(f'"{item.name}" marked as purchased by {user.display_name}!')
    return redirect(url_for('index'))

@app.route('/items/<int:item_id>/unpurchase', methods=['POST'])
@login_required
def unpurchase_item(item_id):
    item = GroceryItem.query.get_or_404(item_id)
    item.purchased = False
    item.purchased_by_id = None
    db.session.commit()
    flash(f'"{item.name}" marked as not purchased.')
    return redirect(url_for('index'))

@app.route('/items/<int:item_id>/delete', methods=['POST'])
@login_required
def delete_item(item_id):
    item = GroceryItem.query.get_or_404(item_id)
    db.session.delete(item)
    db.session.commit()
    flash(f'"{item.name}" removed from list.')
    return redirect(url_for('index'))

@app.route('/items/<int:item_id>/edit', methods=['POST'])
@login_required
def edit_item(item_id):
    item = GroceryItem.query.get_or_404(item_id)
    item.name = request.form.get('name', item.name).strip()
    item.quantity = request.form.get('quantity', item.quantity).strip()
    item.category = request.form.get('category', item.category).strip()
    item.notes = request.form.get('notes', item.notes).strip()
    db.session.commit()
    flash(f'"{item.name}" updated.')
    return redirect(url_for('index'))

# ---------- Grocery API price lookup (simulated) ----------
@app.route('/api/prices', methods=['GET'])
def get_prices():
    """
    Simulated price lookup. In production, call a real grocery API.
    Returns a static set of prices for common items.
    """
    # Simulate a price database
    price_data = {
        'milk': [{'store': 'Walmart', 'price': 3.98}, {'store': 'Kroger', 'price': 4.29}],
        'bread': [{'store': 'Walmart', 'price': 2.48}, {'store': 'Kroger', 'price': 2.99}],
        'eggs': [{'store': 'Walmart', 'price': 3.12}, {'store': 'Kroger', 'price': 3.49}],
        'butter': [{'store': 'Walmart', 'price': 3.68}, {'store': 'Kroger', 'price': 4.19}],
        'chicken': [{'store': 'Walmart', 'price': 6.98}, {'store': 'Kroger', 'price': 7.49}],
        'rice': [{'store': 'Walmart', 'price': 2.74}, {'store': 'Kroger', 'price': 3.29}],
        'pasta': [{'store': 'Walmart', 'price': 1.48}, {'store': 'Kroger', 'price': 1.79}],
        'tomato sauce': [{'store': 'Walmart', 'price': 1.92}, {'store': 'Kroger', 'price': 2.29}],
        'cheese': [{'store': 'Walmart', 'price': 4.98}, {'store': 'Kroger', 'price': 5.49}],
        'yogurt': [{'store': 'Walmart', 'price': 4.56}, {'store': 'Kroger', 'price': 5.19}],
    }
    item_name = request.args.get('item', '').strip().lower()
    if item_name in price_data:
        return jsonify({'prices': price_data[item_name]})
    else:
        return jsonify({'prices': [{'store': 'Unknown', 'price': None}]})

# ---------- Init DB ----------
with app.app_context():
    db.create_all()

if __name__ == '__main__':
    app.run(debug=True)
# hmm
# works
