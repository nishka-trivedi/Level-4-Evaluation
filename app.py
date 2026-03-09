from flask import Flask, render_template, request, redirect, url_for, session, flash
from pymongo.mongo_client import MongoClient
from pymongo.server_api import ServerApi
from bson.objectid import ObjectId
from werkzeug.security import generate_password_hash, check_password_hash
import os
from functools import wraps
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017")
client = MongoClient(MONGO_URI, server_api=ServerApi('1'))
db = client['library_db']
users_col = db['users']
books_col = db['books']


##users_col.create_index('username', unique=True)
##users_col.create_index('email', unique=True)
##books_col.create_index([('title', 'text'), ('author', 'text')])


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated




@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('books'))
    return redirect(url_for('login'))


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email    = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        confirm  = request.form.get('confirm_password', '')

        if not all([username, email, password, confirm]):
            flash('All fields are required.', 'danger')
        elif password != confirm:
            flash('Passwords do not match.', 'danger')
        elif len(password) < 6:
            flash('Password must be at least 6 characters.', 'danger')
        elif users_col.find_one({'$or': [{'username': username}, {'email': email}]}):
            flash('Username or email already exists.', 'danger')
        else:
            users_col.insert_one({
                'username': username,
                'email': email,
                'password': generate_password_hash(password),
                'created_at': datetime.utcnow()
            })
            flash('Account created! Please log in.', 'success')
            return redirect(url_for('login'))

    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        user = users_col.find_one({'username': username})
        if user and check_password_hash(user['password'], password):
            session['user_id']  = str(user['_id'])
            session['username'] = user['username']
            flash(f"Welcome back, {user['username']}!", 'success')
            return redirect(url_for('books'))
        flash('Invalid username or password.', 'danger')

    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))



@app.route('/books')
@login_required
def books():
    query   = request.args.get('q', '').strip()
    sort_by = request.args.get('sort', 'title')
    status  = request.args.get('status', '')

    filter_doc = {'user_id': session['user_id']}

    if query:
        filter_doc['$or'] = [
            {'title':  {'$regex': query, '$options': 'i'}},
            {'author': {'$regex': query, '$options': 'i'}},
        ]
    if status:
        filter_doc['status'] = status

    sort_map = {
        'title':   ('title',   1),
        'author':  ('author',  1),
        'year':    ('year',   -1),
        'added':   ('added_at',-1),
        'rating':  ('rating', -1),
    }
    sort_field, sort_dir = sort_map.get(sort_by, ('title', 1))
    book_list = list(books_col.find(filter_doc).sort(sort_field, sort_dir))

   
    all_user_books = list(books_col.find({'user_id': session['user_id']}))
    stats = {
        'total':    len(all_user_books),
        'read':     sum(1 for b in all_user_books if b.get('status') == 'Read'),
        'reading':  sum(1 for b in all_user_books if b.get('status') == 'Reading'),
        'wishlist': sum(1 for b in all_user_books if b.get('status') == 'Wishlist'),
    }

    return render_template('books.html', books=book_list, query=query,
                           sort=sort_by, status=status, stats=stats)


@app.route('/books/add', methods=['GET', 'POST'])
@login_required
def add_book():
    if request.method == 'POST':
        title  = request.form.get('title', '').strip()
        author = request.form.get('author', '').strip()

        if not title or not author:
            flash('Title and author are required.', 'danger')
        else:
            books_col.insert_one({
                'user_id':     session['user_id'],
                'title':       title,
                'author':      author,
                'year':        request.form.get('year', '').strip(),
                'genre':       request.form.get('genre', '').strip(),
                'isbn':        request.form.get('isbn', '').strip(),
                'status':      request.form.get('status', 'Wishlist'),
                'rating':      int(request.form.get('rating') or 0),
                'notes':       request.form.get('notes', '').strip(),
                'cover_url':   request.form.get('cover_url', '').strip(),
                'added_at':    datetime.utcnow(),
                'updated_at':  datetime.utcnow(),
            })
            flash(f'"{title}" added to your library!', 'success')
            return redirect(url_for('books'))

    return render_template('book_form.html', book=None, action='Add')


@app.route('/books/edit/<book_id>', methods=['GET', 'POST'])
@login_required
def edit_book(book_id):
    book = books_col.find_one({'_id': ObjectId(book_id), 'user_id': session['user_id']})
    if not book:
        flash('Book not found.', 'danger')
        return redirect(url_for('books'))

    if request.method == 'POST':
        title  = request.form.get('title', '').strip()
        author = request.form.get('author', '').strip()

        if not title or not author:
            flash('Title and author are required.', 'danger')
        else:
            books_col.update_one(
                {'_id': ObjectId(book_id)},
                {'$set': {
                    'title':      title,
                    'author':     author,
                    'year':       request.form.get('year', '').strip(),
                    'genre':      request.form.get('genre', '').strip(),
                    'isbn':       request.form.get('isbn', '').strip(),
                    'status':     request.form.get('status', 'Wishlist'),
                    'rating':     int(request.form.get('rating') or 0),
                    'notes':      request.form.get('notes', '').strip(),
                    'cover_url':  request.form.get('cover_url', '').strip(),
                    'updated_at': datetime.utcnow(),
                }}
            )
            flash(f'"{title}" updated!', 'success')
            return redirect(url_for('books'))

    return render_template('book_form.html', book=book, action='Edit')


@app.route('/books/delete/<book_id>', methods=['POST'])
@login_required
def delete_book(book_id):
    book = books_col.find_one({'_id': ObjectId(book_id), 'user_id': session['user_id']})
    if book:
        books_col.delete_one({'_id': ObjectId(book_id)})
        flash(f'"{book["title"]}" removed from your library.', 'info')
    return redirect(url_for('books'))


@app.route('/books/view/<book_id>')
@login_required
def view_book(book_id):
    book = books_col.find_one({'_id': ObjectId(book_id), 'user_id': session['user_id']})
    if not book:
        flash('Book not found.', 'danger')
        return redirect(url_for('books'))
    return render_template('book_detail.html', book=book)


if __name__ == '__main__':
    app.run(debug=True)