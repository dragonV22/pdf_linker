from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, BooleanField, SubmitField, SelectField, TextAreaField
from wtforms.validators import DataRequired, Length, Email, Optional

class LoginForm(FlaskForm):
    """Login form"""
    username = StringField('Username', validators=[DataRequired(), Length(min=1, max=80)])
    password = PasswordField('Password', validators=[DataRequired()])
    remember = BooleanField('Keep me logged in')
    submit = SubmitField('Login')

class UserRegistrationForm(FlaskForm):
    """User registration form"""
    username = StringField('Username', validators=[DataRequired(), Length(min=3, max=80)])
    email = StringField('Email address', validators=[DataRequired(), Email()])
    password = PasswordField('Password', validators=[DataRequired(), Length(min=6)])
    submit = SubmitField('Register')

class PayPalSettingsForm(FlaskForm):
    """PayPal settings form"""
    client_id = StringField('Client ID', validators=[Optional()])
    client_secret = StringField('Client Secret', validators=[Optional()])
    paypal_mode = SelectField('PayPal Mode', 
                             choices=[('sandbox', 'Sandbox'), ('live', 'Live')],
                             default='sandbox')
    submit = SubmitField('Save')

class UserProfileForm(FlaskForm):
    """User profile form"""
    email = StringField('Email address', validators=[DataRequired(), Email()])
    submit = SubmitField('Update')

class PasswordChangeForm(FlaskForm):
    """Password change form"""
    current_password = PasswordField('Current password', validators=[DataRequired()])
    new_password = PasswordField('New password', validators=[DataRequired(), Length(min=6)])
    confirm_password = PasswordField('Confirm new password', validators=[DataRequired()])
    submit = SubmitField('Change')
