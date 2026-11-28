package com.sync.cinderbox.cloud.core;

import java.io.ByteArrayInputStream;
import java.io.FilterInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.zip.GZIPInputStream;
import javax.xml.parsers.ParserConfigurationException;
import javax.xml.parsers.SAXParserFactory;
import org.xml.sax.Attributes;
import org.xml.sax.InputSource;
import org.xml.sax.SAXException;
import org.xml.sax.SAXParseException;
import org.xml.sax.XMLReader;
import org.xml.sax.ext.LexicalHandler;
import org.xml.sax.helpers.DefaultHandler;

/** Checks standard save XML without changing the raw bytes used for hashes or transport. */
public final class SaveValidator {
    static final int MAX_BYTES = 64 * 1024 * 1024;
    private static final String LEXICAL = "http://xml.org/sax/properties/lexical-handler";
    private SaveValidator() { }

    public static void validate(String name, String farm, byte[] raw) throws IOException {
        visit(name, farm, raw, null);
    }

    /** Runs a read-only visitor behind exactly the same bounded, DTD-free XML gate. */
    static void visit(String name, String farm, byte[] raw, DefaultHandler visitor) throws IOException {
        String expected = expectedRoot(name, farm);
        if (raw == null || raw.length == 0 || raw.length > MAX_BYTES)
            throw new IOException("Save file is empty or exceeds 64 MiB");
        boolean gzip = raw.length >= 2 && (raw[0] & 255) == 0x1f && (raw[1] & 255) == 0x8b;
        try (InputStream encoded = new ByteArrayInputStream(raw);
             InputStream decoded = gzip ? new GZIPInputStream(encoded, 8192) : encoded;
             InputStream bounded = new BoundedInputStream(decoded)) {
            SAXParserFactory factory = SAXParserFactory.newInstance();
            factory.setNamespaceAware(true);
            factory.setValidating(false);
            XMLReader reader = factory.newSAXParser().getXMLReader();
            // Android's SAX implementation does not support every Xerces/JAXP feature.
            // These are defense in depth: the required lexical handler rejects every
            // DTD before its subset is processed, and the resolver forbids external I/O.
            feature(reader, "http://javax.xml.XMLConstants/feature/secure-processing", true);
            feature(reader, "http://xml.org/sax/features/external-general-entities", false);
            feature(reader, "http://xml.org/sax/features/external-parameter-entities", false);
            feature(reader, "http://apache.org/xml/features/nonvalidating/load-external-dtd", false);
            feature(reader, "http://apache.org/xml/features/disallow-doctype-decl", true);
            property(reader, "http://javax.xml.XMLConstants/property/accessExternalDTD", "");
            property(reader, "http://javax.xml.XMLConstants/property/accessExternalSchema", "");
            StrictHandler handler = new StrictHandler(expected, visitor);
            reader.setProperty(LEXICAL, handler); // Mandatory. Unsupported readers fail closed.
            reader.setContentHandler(handler);
            reader.setErrorHandler(handler);
            reader.setEntityResolver(handler);
            // SAX readers may close their input; retain ownership until the footer drain.
            reader.parse(new InputSource(new FilterInputStream(bounded) {
                @Override public void close() { }
            }));
            // Validate GZIP footer/CRC and decoded-size limits even if a SAX reader buffers EOF.
            byte[] tail = new byte[8192];
            while (bounded.read(tail) != -1) { }
            if (!handler.sawRoot) throw new IOException("Save XML has no document root");
        } catch (ParserConfigurationException | SAXException error) {
            throw new IOException("Invalid standard save XML", error);
        }
    }

    private static String expectedRoot(String name, String farm) throws IOException {
        if (farm == null || farm.isEmpty() || farm.equals(".") || farm.equals("..") ||
            farm.indexOf('/') >= 0 || farm.indexOf((char)92) >= 0 || farm.indexOf(':') >= 0 || farm.indexOf(0) >= 0)
            throw new IOException("Invalid farm name");
        if ("SaveGameInfo".equals(name) || "SaveGameInfo_old".equals(name)) return "Farmer";
        if (farm.equals(name) || (farm + "_old").equals(name)) return "SaveGame";
        throw new IOException("Not a standard save filename");
    }

    private static void feature(XMLReader reader, String name, boolean value) {
        try { reader.setFeature(name, value); } catch (SAXException unsupported) { }
    }
    private static void property(XMLReader reader, String name, String value) {
        try { reader.setProperty(name, value); } catch (SAXException unsupported) { }
    }

    private static final class StrictHandler extends DefaultHandler implements LexicalHandler {
        private final String expected;
        private final DefaultHandler visitor;
        private int depth;
        private boolean sawRoot;
        StrictHandler(String expected, DefaultHandler visitor) { this.expected = expected; this.visitor = visitor; }
        @Override public void startElement(String uri, String local, String qualified, Attributes attributes) throws SAXException {
            if (depth == 0) {
                String root = local == null || local.isEmpty() ? qualified : local;
                if (sawRoot || !expected.equals(root) || (uri != null && !uri.isEmpty()) ||
                    (qualified != null && qualified.indexOf(':') >= 0))
                    throw new SAXException("Unexpected save document root");
                sawRoot = true;
            }
            if (++depth > 256) throw new SAXException("Save XML nesting exceeds 256 elements");
            if (visitor != null) visitor.startElement(uri, local, qualified, attributes);
        }
        @Override public void endElement(String uri, String local, String qualified) throws SAXException {
            if (visitor != null) visitor.endElement(uri, local, qualified);
            depth--;
        }
        @Override public void characters(char[] text, int start, int length) throws SAXException {
            if (visitor != null) visitor.characters(text, start, length);
        }
        @Override public InputSource resolveEntity(String publicId, String systemId) throws SAXException {
            throw new SAXException("External XML entities are forbidden");
        }
        @Override public void error(SAXParseException error) throws SAXException { throw error; }
        @Override public void fatalError(SAXParseException error) throws SAXException { throw error; }
        @Override public void startDTD(String name, String publicId, String systemId) throws SAXException {
            throw new SAXException("DTD declarations are forbidden");
        }
        @Override public void endDTD() { }
        @Override public void startEntity(String name) { }
        @Override public void endEntity(String name) { }
        @Override public void startCDATA() { }
        @Override public void endCDATA() { }
        @Override public void comment(char[] text, int start, int length) { }
    }

    private static final class BoundedInputStream extends FilterInputStream {
        private long count;
        BoundedInputStream(InputStream input) { super(input); }
        private void consumed(int length) throws IOException {
            if (length > 0 && (count += length) > MAX_BYTES) throw new IOException("Decoded save exceeds 64 MiB");
        }
        @Override public int read() throws IOException {
            int value = in.read();
            if (value != -1) consumed(1);
            return value;
        }
        @Override public int read(byte[] buffer, int offset, int length) throws IOException {
            if (length == 0) return 0;
            int allowed = (int)Math.min((long)length, MAX_BYTES - count + 1);
            int read = in.read(buffer, offset, allowed);
            consumed(read);
            return read;
        }
        @Override public long skip(long length) throws IOException {
            if (length <= 0) return 0;
            byte[] buffer = new byte[(int)Math.min(length, 8192)];
            long skipped = 0;
            while (skipped < length) {
                int read = read(buffer, 0, (int)Math.min(buffer.length, length - skipped));
                if (read == -1) break;
                skipped += read;
            }
            return skipped;
        }
    }
}
